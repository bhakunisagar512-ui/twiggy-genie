// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/services/api", () => {
  class ApiError extends Error { constructor(public code: string, message: string, public status: number) { super(message); } }
  return { ApiError, getToken: () => "t", setToken: () => {}, api: { orders: vi.fn(), order: vi.fn(), cancelOrder: vi.fn(), markRead: vi.fn() }, streamOrders: vi.fn(() => Promise.reject(new Error("sse off"))) };
});
import { api } from "@/services/api";
import { OrdersPage } from "@/features/orders/OrdersPage";
import { OrderTimeline } from "@/features/orders/OrderTimeline";
import { OrderPlacedCard } from "@/features/chat/OrderPlacedCard";
import { CancelCountdown } from "@/components/CancelCountdown";
import type { Order } from "@/types";

const A = api as any;
const PLACED = "2026-03-01T10:00:00.000Z";
const at = (sec: number) => new Date(Date.parse(PLACED) + sec * 1000).toISOString();
/** An order as the backend would serialise it `nowSec` seconds after placement. */
const order = (nowSec: number, over: Partial<Order> = {}): Order => ({
  order_id: "TWABC123", status: "PLACED", restaurant_name: "Spice Hub", items: [{ name: "Paneer", quantity: 1, unit_price: 200 }],
  total: 225, subtotal: 200, delivery_fee: 25, eta_min: 30, eta_remaining_min: 28, placed_at: PLACED,
  history: [{ status: "PLACED", at: PLACED }], cancellation_deadline: at(180), cancellable: nowSec < 180,
  cancel_seconds_remaining: Math.max(0, 180 - nowSec), accepted_at: null, server_time: at(nowSec), ...over });

beforeEach(() => { vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"] }); vi.setSystemTime(new Date("2020-01-01T00:00:00Z")); /* device clock is badly wrong on purpose */ });
afterEach(() => { cleanup(); vi.clearAllMocks(); vi.useRealTimers(); });
const text = (id: string) => screen.getByTestId(id).textContent;

describe("cancellation countdown", () => {
  it("starts at 03:00 right after placement, with explanatory text and a Cancel button", () => {
    render(<CancelCountdown order={order(0)} onCancel={() => {}} />);
    expect(text("countdown-time")).toBe("03:00");
    expect(text("cancel-countdown")).toContain("You can cancel your order for the next 3 minutes.");
    expect(screen.getByTestId("cancel-order")).toBeTruthy();
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("100");
  });

  it("is accurate after a refresh: derived from backend deadline/server time, not from when the page loaded", () => {
    render(<CancelCountdown order={order(125)} onCancel={() => {}} />);   // page reloaded 125s after placement
    expect(text("countdown-time")).toBe("00:55");
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("31");
  });

  it("ticks down, and on expiry hides Cancel, shows the waiting state and asks the backend to refresh", () => {
    const onExpire = vi.fn();
    render(<CancelCountdown order={order(177)} onCancel={() => {}} onExpire={onExpire} />);
    expect(text("countdown-time")).toBe("00:03");
    act(() => { vi.advanceTimersByTime(1000); });
    expect(text("countdown-time")).toBe("00:02");
    act(() => { vi.advanceTimersByTime(2500); });
    expect(screen.queryByTestId("cancel-order")).toBeNull();
    expect(text("awaiting-restaurant")).toContain("Waiting for restaurant confirmation");
    expect(onExpire).toHaveBeenCalledTimes(1);
  });

  it("never shows a cancel option for orders the backend says are past the window or have no deadline (legacy)", () => {
    const { rerender } = render(<CancelCountdown order={order(200, { status: "AWAITING_ACCEPTANCE" })} onCancel={() => {}} />);
    expect(screen.queryByTestId("cancel-order")).toBeNull();
    rerender(<CancelCountdown order={order(0, { cancellation_deadline: null, cancellable: false })} onCancel={() => {}} />);
    expect(screen.queryByTestId("cancel-order")).toBeNull();
  });
});

describe("timeline", () => {
  it("shows AWAITING_ACCEPTANCE and does not mark Preparing until acceptance", () => {
    render(<OrderTimeline order={order(200, { status: "AWAITING_ACCEPTANCE", history: [{ status: "PLACED", at: PLACED }, { status: "AWAITING_ACCEPTANCE", at: at(180) }] })} />);
    const rows = screen.getByTestId("timeline").querySelectorAll("li");
    const by = (label: string) => Array.from(rows).find((r) => r.textContent?.includes(label))!;
    expect(by("Awaiting restaurant").getAttribute("data-done")).toBe("true");
    expect(by("Awaiting restaurant").getAttribute("aria-current")).toBe("step");
    expect(by("Preparing").getAttribute("data-done")).toBe("false");
  });
  it("shows Accepted (not yet Preparing) right after the restaurant accepts", () => {
    render(<OrderTimeline order={order(250, { status: "ACCEPTED", accepted_at: at(240), history: [{ status: "PLACED", at: PLACED }, { status: "AWAITING_ACCEPTANCE", at: at(180) }, { status: "ACCEPTED", at: at(240) }] })} />);
    const rows = Array.from(screen.getByTestId("timeline").querySelectorAll("li"));
    const by = (l: string) => rows.find((r) => r.textContent?.includes(l))!;
    expect(by("Accepted").getAttribute("data-done")).toBe("true");
    expect(by("Accepted").getAttribute("aria-current")).toBe("step");
    expect(by("Preparing").getAttribute("data-done")).toBe("false");
  });
  it("shows Preparing once accepted", () => {
    render(<OrderTimeline order={order(300, { status: "PREPARING", accepted_at: at(250), history: [{ status: "PLACED", at: PLACED }, { status: "AWAITING_ACCEPTANCE", at: at(180) }, { status: "PREPARING", at: at(250) }] })} />);
    const rows = Array.from(screen.getByTestId("timeline").querySelectorAll("li"));
    expect(rows.find((r) => r.textContent?.includes("Preparing"))!.getAttribute("data-done")).toBe("true");
  });
});

describe("orders page + placed card", () => {
  it("cancels through the API and confirms; surfaces backend refusals", async () => {
    vi.useRealTimers();
    const live = { ...order(0), placed_at: new Date().toISOString(), server_time: new Date().toISOString(), cancellation_deadline: new Date(Date.now() + 180000).toISOString() };
    A.orders.mockResolvedValue([live]);
    A.cancelOrder.mockResolvedValueOnce({ ...live, status: "CANCELLED" });
    render(<OrdersPage version={0} focusOrderId="TWABC123" />);
    fireEvent.click(await screen.findByTestId("cancel-order"));
    await waitFor(() => expect(A.cancelOrder).toHaveBeenCalledWith("TWABC123"));
    expect((await screen.findByTestId("cancel-note")).textContent).toContain("cancelled");
    A.cancelOrder.mockRejectedValueOnce(new Error("The 3-minute cancellation window has ended"));
    fireEvent.click(await screen.findByTestId("cancel-order"));
    await waitFor(() => expect(screen.getByTestId("cancel-note").textContent).toContain("window has ended"));
  });

  it("shows accepted time on the order page", async () => {
    vi.useRealTimers();
    A.orders.mockResolvedValue([order(300, { status: "PREPARING", accepted_at: at(250), history: [{ status: "PLACED", at: PLACED }, { status: "AWAITING_ACCEPTANCE", at: at(180) }, { status: "PREPARING", at: at(250) }] })]);
    render(<OrdersPage version={0} focusOrderId="TWABC123" />);
    expect((await screen.findByTestId("accepted-at")).textContent).toContain("Restaurant accepted at");
    expect(screen.queryByTestId("cancel-order")).toBeNull();
  });

  it("order-placed card appears with a 03:00 countdown and re-reads the order from the backend", async () => {
    A.order.mockResolvedValue(order(2));
    render(<OrderPlacedCard events={[{ id: "1", tool: "place_order", label: "", ok: true, done: true, data: order(0) }]} />);
    expect(text("order-placed-card")).toContain("Order confirmed");
    expect(A.order).toHaveBeenCalledWith("TWABC123");
    await act(async () => { await Promise.resolve(); });
    expect(text("countdown-time")).toBe("02:58");
    expect(screen.getByTestId("cancel-order")).toBeTruthy();
  });
});
