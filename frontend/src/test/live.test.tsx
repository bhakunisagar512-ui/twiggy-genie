// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/services/api", () => {
  class ApiError extends Error { constructor(public code: string, message: string, public status: number) { super(message); } }
  return {
    ApiError, getToken: () => "t", setToken: () => {}, streamOrders: vi.fn(),
    api: { orders: vi.fn(), order: vi.fn(), cancelOrder: vi.fn(), markRead: vi.fn(), preferences: vi.fn(), setPreferences: vi.fn(), resetPreferences: vi.fn() },
  };
});
import { api, streamOrders } from "@/services/api";
import { OrdersPage } from "@/features/orders/OrdersPage";
import { PreferencesCard } from "@/features/profile/PreferencesCard";
import { useLiveOrders } from "@/hooks/useLiveOrders";
import type { Order, Preferences } from "@/types";

const A = api as any;
const S = streamOrders as any;
const PLACED = "2026-03-01T10:00:00.000Z";
const at = (sec: number) => new Date(Date.parse(PLACED) + sec * 1000).toISOString();
const order = (over: Partial<Order> = {}): Order => ({
  order_id: "TWLIVE001", status: "AWAITING_ACCEPTANCE", restaurant_name: "Spice Hub", items: [{ name: "Paneer", quantity: 1, unit_price: 200 }],
  total: 225, subtotal: 200, delivery_fee: 25, eta_min: 30, eta_remaining_min: 28, placed_at: PLACED,
  history: [{ status: "PLACED", at: PLACED }, { status: "AWAITING_ACCEPTANCE", at: at(180) }], cancellation_deadline: at(180), cancellable: false,
  cancel_seconds_remaining: 0, accepted_at: null, server_time: at(200), ...over });

/** A controllable SSE connection: tests push frames, end it, or observe the abort. */
function fakeStream() {
  const conns: { emit: (ev: string, data: any, id?: number | null) => void; end: () => void; signal: AbortSignal; lastId: number | null }[] = [];
  S.mockImplementation((onEvent: any, lastId: number | null, signal: AbortSignal) => new Promise<void>((resolve) => {
    conns.push({ emit: (ev, data, id = null) => act(() => onEvent(ev, data, id)), end: () => resolve(), signal, lastId });
    signal.addEventListener("abort", () => resolve());
  }));
  return conns;
}
beforeEach(() => { A.orders.mockResolvedValue([order()]); A.markRead.mockResolvedValue({ unread_count: 0 }); });
afterEach(() => { cleanup(); vi.clearAllMocks(); S.mockReset(); });

describe("live order tracking (SSE)", () => {
  it("updates the timeline from a pushed event without any new polling request", async () => {
    const conns = fakeStream();
    render(<OrdersPage version={0} focusOrderId="TWLIVE001" />);
    await screen.findByTestId("order-detail");
    await waitFor(() => expect(conns.length).toBe(1));
    conns[0].emit("snapshot", { orders: [order()] }, 5);
    await waitFor(() => expect(screen.getByTestId("live-indicator").getAttribute("data-state")).toBe("live"));
    const polls = A.orders.mock.calls.length;
    conns[0].emit("status", { order_id: "TWLIVE001", status: "ACCEPTED", order: order({ status: "ACCEPTED", accepted_at: at(205), history: [{ status: "PLACED", at: PLACED }, { status: "AWAITING_ACCEPTANCE", at: at(180) }, { status: "ACCEPTED", at: at(205) }] }) }, 6);
    const rows = () => Array.from(screen.getByTestId("timeline").querySelectorAll("li"));
    await waitFor(() => expect(rows().find((r) => r.textContent?.includes("Accepted"))!.getAttribute("data-done")).toBe("true"));
    expect(screen.getByTestId("accepted-at")).toBeTruthy();
    conns[0].emit("status", { order_id: "TWLIVE001", status: "PREPARING", order: order({ status: "PREPARING", accepted_at: at(205) }) }, 7);
    await waitFor(() => expect(screen.getAllByText(/Preparing/).length).toBeGreaterThan(0));
    expect(A.orders.mock.calls.length).toBe(polls);                        // pushed, not polled
  });

  it("falls back to polling when SSE is unavailable and says so", async () => {
    S.mockRejectedValue(new Error("503"));
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "setTimeout", "clearTimeout"] });
    render(<OrdersPage version={0} focusOrderId="TWLIVE001" />);
    await act(async () => { await Promise.resolve(); await Promise.resolve(); });
    expect(screen.getByTestId("live-indicator").getAttribute("data-state")).toBe("polling");
    const n = A.orders.mock.calls.length;
    await act(async () => { vi.advanceTimersByTime(4100); });
    expect(A.orders.mock.calls.length).toBeGreaterThan(n);                 // existing polling still drives updates
    vi.useRealTimers();
  });

  it("closes the connection when the user leaves the view", async () => {
    const conns = fakeStream();
    const { unmount } = render(<OrdersPage version={0} focusOrderId="TWLIVE001" />);
    await waitFor(() => expect(conns.length).toBe(1));
    expect(conns[0].signal.aborted).toBe(false);
    unmount();
    expect(conns[0].signal.aborted).toBe(true);
  });
});

describe("useLiveOrders", () => {
  it("resumes from the last event id after a dropped connection and ignores duplicate events", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const conns = fakeStream();
    const got: string[] = [];
    renderHook(() => useLiveOrders((os, kind) => got.push(`${kind}:${os[0]?.status}`)));
    await act(async () => { await Promise.resolve(); });
    conns[0].emit("snapshot", { orders: [order({ status: "PLACED" })] }, 3);
    conns[0].emit("status", { order: order({ status: "AWAITING_ACCEPTANCE" }) }, 4);
    conns[0].emit("status", { order: order({ status: "AWAITING_ACCEPTANCE" }) }, 4);   // duplicate id
    expect(got).toEqual(["snapshot:PLACED", "update:AWAITING_ACCEPTANCE"]);
    conns[0].end();                                                                    // server restart / network drop
    await act(async () => { await Promise.resolve(); vi.advanceTimersByTime(1100); await Promise.resolve(); });
    expect(conns.length).toBe(2);
    expect(conns[1].lastId).toBe(4);                                                   // Last-Event-ID resume
    vi.useRealTimers();
  });
});

const prefs = (over: Partial<Preferences> = {}): Preferences => ({
  learned: { orders_considered: 3, restaurants: [{ restaurant_id: "R1", name: "Spice Hub", orders: 3, strength: "established" }],
    cuisines: [{ cuisine: "North Indian", orders: 3, strength: "established" }], dishes: [{ dish_id: "D1", name: "Paneer Tikka", restaurant_name: "Spice Hub", times: 2, strength: "established" }],
    typical_order_total: { min: 200, median: 250, max: 300 }, typical_dish_price: 200, veg_share: 1 },
  explicit: { likes: ["biryani"], dislikes: [] }, reset_at: null, profile: { diet: "veg", allergens: [], default_budget: null },
  note: "Your diet, allergens and budget settings always take priority over remembered preferences.",
  suggestions: [{ restaurant_id: "R1", restaurant_name: "Spice Hub", dish_id: "D1", dish_name: "Paneer Tikka", price: 200, reason: "You've ordered from Spice Hub 3 times" }], ...over });

describe("preference memory UI", () => {
  it("shows learned preferences with the reason, the priority note, and lets the user add / remove / forget", async () => {
    A.preferences.mockResolvedValue(prefs());
    A.setPreferences.mockImplementation(async (b: any) => prefs({ explicit: { likes: b.likes ?? ["biryani"], dislikes: b.dislikes ?? [] } }));
    A.resetPreferences.mockResolvedValue(prefs({ learned: { ...prefs().learned, orders_considered: 0, restaurants: [], cuisines: [], dishes: [], typical_order_total: null }, explicit: { likes: [], dislikes: [] }, suggestions: [] }));
    render(<PreferencesCard />);
    expect((await screen.findByTestId("prefs-learned")).textContent).toContain("North Indian (3×, established)");
    expect(screen.getByTestId("prefs-suggestions").textContent).toContain("You've ordered from Spice Hub 3 times");
    expect(screen.getByTestId("prefs-card").textContent).toContain("always take priority");
    fireEvent.change(screen.getByLabelText("Preference type"), { target: { value: "dislikes" } });
    fireEvent.change(screen.getByLabelText("Dish or ingredient"), { target: { value: "mushroom" } });
    fireEvent.click(screen.getByText("Add"));
    await waitFor(() => expect(A.setPreferences).toHaveBeenCalledWith({ dislikes: ["mushroom"] }));
    fireEvent.click(screen.getByLabelText("Remove biryani"));
    await waitFor(() => expect(A.setPreferences).toHaveBeenCalledWith({ likes: [] }));
    fireEvent.click(screen.getByTestId("prefs-reset"));
    expect(A.resetPreferences).not.toHaveBeenCalled();                   // needs a second, explicit click
    fireEvent.click(screen.getByTestId("prefs-reset-confirm"));
    await waitFor(() => expect(A.resetPreferences).toHaveBeenCalledTimes(1));
    expect((await screen.findByTestId("prefs-empty")).textContent).toContain("Nothing yet");
  });
});
