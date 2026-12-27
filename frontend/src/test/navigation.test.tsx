// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MobileNav } from "@/components/MobileNav";
import { PageHeader } from "@/components/PageHeader";
import { Sheet } from "@/components/Sheet";
import { Sidebar } from "@/components/Sidebar";
import { LangContext } from "@/contexts/AppContext";
import { NavContext } from "@/contexts/NavContext";
import { NotificationsPage } from "@/features/notifications/NotificationsPage";
import { parseHash, toHash, useRoute } from "@/lib/route";
import type { NotificationsData, User } from "@/types";

afterEach(() => { cleanup(); window.location.hash = ""; });

const user: User = { id: "u", email: "a@b.c", name: "Asha", diet: "veg", allergens: [], city: "Pune", default_budget: null, language: "en", address: null };
const nd = (items: Partial<NotificationsData["items"][0]>[], unread = 1): NotificationsData => ({ unread_count: unread, latest: null,
  items: items.map((i, k) => ({ id: k + 1, order_id: "TW1", status: "PLACED", message: "Order #TW1 was placed", created_at: "2026-01-01T10:00:00Z", read: false, ...i })) });

describe("hash routing", () => {
  it("parses and builds routes (unknown => Home)", () => {
    expect(parseHash("")).toEqual({ view: "chat", orderId: null });
    expect(parseHash("#/")).toEqual({ view: "chat", orderId: null });
    expect(parseHash("#/orders")).toEqual({ view: "orders", orderId: null });
    expect(parseHash("#/orders/TW123")).toEqual({ view: "orders", orderId: "TW123" });
    expect(parseHash("#/favorites")).toEqual({ view: "favorites", orderId: null });
    expect(parseHash("#/notifications")).toEqual({ view: "notifications", orderId: null });
    expect(parseHash("#/profile/x")).toEqual({ view: "profile", orderId: null });
    expect(parseHash("#/nope")).toEqual({ view: "chat", orderId: null });
    expect(toHash("chat")).toBe("#/"); expect(toHash("orders", "TW1")).toBe("#/orders/TW1"); expect(toHash("favorites", "TW1")).toBe("#/favorites");
  });
  it("go() updates the view and the browser back button restores the previous one", async () => {
    const { result } = renderHook(() => useRoute());
    expect(result.current.view).toBe("chat");
    await act(async () => { result.current.go("orders"); await new Promise((r) => setTimeout(r, 20)); });
    expect(result.current.view).toBe("orders");
    await act(async () => { result.current.go("orders", "TW9"); await new Promise((r) => setTimeout(r, 20)); });
    expect(result.current).toMatchObject({ view: "orders", orderId: "TW9" });
    await act(async () => { window.history.back(); await new Promise((r) => setTimeout(r, 50)); });
    expect(result.current).toMatchObject({ view: "orders", orderId: null });          // detail -> list
    await act(async () => { window.history.back(); await new Promise((r) => setTimeout(r, 50)); });
    expect(result.current.view).toBe("chat");                                         // list -> home
  });
  it("navigating to the page you are already on does not add a history entry", async () => {
    const { result } = renderHook(() => useRoute());
    await act(async () => { result.current.go("favorites"); await new Promise((r) => setTimeout(r, 20)); });
    const len = window.history.length;
    await act(async () => { result.current.go("favorites"); await new Promise((r) => setTimeout(r, 20)); });
    expect(window.history.length).toBe(len);
  });
});

describe("navigation controls", () => {
  it("bottom nav marks the active page, shows the unread badge and navigates", () => {
    const go = vi.fn();
    render(<MobileNav view="orders" go={go} unread={3} />);
    const nav = screen.getByRole("navigation", { name: "Primary" });
    expect(nav.querySelectorAll("button").length).toBe(5);
    expect(nav.querySelector('[aria-current="page"]')?.textContent).toContain("Orders");
    expect(nav.querySelectorAll('[aria-current="page"]').length).toBe(1);
    expect(screen.getByTestId("mnav-notifications").textContent).toContain("3");
    fireEvent.click(screen.getByTestId("mnav-favorites")); expect(go).toHaveBeenCalledWith("favorites");
    fireEvent.click(screen.getByTestId("mnav-chat")); expect(go).toHaveBeenCalledWith("chat");
  });
  it("bottom nav caps the badge and localises labels", () => {
    render(<LangContext.Provider value="hi"><MobileNav view="chat" go={vi.fn()} unread={25} /></LangContext.Provider>);
    expect(screen.getByTestId("mnav-notifications").textContent).toContain("9+");
    expect(screen.getByTestId("mnav-chat").textContent).toContain("होम");
  });
  it("secondary pages get a Back-to-Home control and a cart button with the item count", () => {
    const go = vi.fn(), openCart = vi.fn();
    render(<NavContext.Provider value={{ go, cartCount: 4, openCart }}><PageHeader title="Your favorites" /></NavContext.Provider>);
    expect(screen.getByRole("heading").textContent).toBe("Your favorites");
    fireEvent.click(screen.getByTestId("back-home")); expect(go).toHaveBeenCalledWith("chat");
    expect(screen.getByTestId("cart-button").textContent).toContain("4");
    fireEvent.click(screen.getByTestId("cart-button")); expect(openCart).toHaveBeenCalled();
  });
  it("desktop sidebar: logo goes Home, active item is marked, notifications carry a badge", () => {
    const setView = vi.fn();
    render(<Sidebar user={user} view="favorites" setView={setView} conversations={[]} activeId={null} onNew={vi.fn()} onOpen={vi.fn()} onDelete={vi.fn()} onLogout={vi.fn()}
      notifications={{ unread_count: 2, latest: null, items: [] }} />);
    expect(screen.getByTestId("nav-favorites").getAttribute("aria-current")).toBe("page");
    expect(screen.getByTestId("nav-orders").getAttribute("aria-current")).toBeNull();
    expect(screen.getByTestId("nav-notifications").textContent).toContain("2");
    fireEvent.click(screen.getByTestId("logo-home")); expect(setView).toHaveBeenCalledWith("chat");
    fireEvent.click(screen.getByTestId("nav-chat")); expect(setView).toHaveBeenLastCalledWith("chat");
    fireEvent.click(screen.getByTestId("nav-notifications")); expect(setView).toHaveBeenLastCalledWith("notifications");
  });
  it("mobile drawer variant: history + new conversation only (no duplicate navigation), and closes after use", () => {
    const onNavigate = vi.fn(), onOpen = vi.fn(), setView = vi.fn();
    render(<Sidebar variant="drawer" user={user} view="chat" setView={setView} conversations={[{ id: "c1", title: "Paneer chat" }]} activeId={null} onNew={vi.fn()} onOpen={onOpen} onDelete={vi.fn()} onLogout={vi.fn()} onNavigate={onNavigate} />);
    expect(screen.queryByTestId("nav-orders")).toBeNull(); expect(screen.queryByTestId("notif-tag")).toBeNull();
    fireEvent.click(screen.getByText("Paneer chat")); expect(onOpen).toHaveBeenCalledWith("c1"); expect(setView).toHaveBeenCalledWith("chat"); expect(onNavigate).toHaveBeenCalled();
  });
});

describe("Sheet (cart / history on small screens)", () => {
  it("renders only when open; backdrop, close button and Escape all close it", () => {
    const onClose = vi.fn();
    const { rerender } = render(<Sheet open={false} onClose={onClose} side="right" title="Cart" closeLabel="Close cart"><p>content</p></Sheet>);
    expect(screen.queryByRole("dialog")).toBeNull();
    rerender(<Sheet open onClose={onClose} side="right" title="Cart" closeLabel="Close cart"><p>content</p></Sheet>);
    expect(screen.getByRole("dialog", { name: "Cart" }).textContent).toContain("content");
    fireEvent.click(screen.getByTestId("sheet-backdrop")); fireEvent.click(screen.getByRole("button", { name: "Close cart" })); fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(3);
  });
});

describe("Notifications page", () => {
  const wrap = (ui: React.ReactNode) => <NavContext.Provider value={{ go: vi.fn(), cartCount: 0, openCart: vi.fn() }}>{ui}</NavContext.Provider>;
  it("lists real notifications with unread state; opening one goes to its order; mark-all-read", () => {
    const open = vi.fn(), all = vi.fn();
    render(wrap(<NotificationsPage data={nd([{ id: 1, order_id: "TW1", message: "Order #TW1 is preparing" }, { id: 2, order_id: "TW2", message: "Order #TW2 was placed", read: true }])} onOpenOrder={open} onMarkAllRead={all} />));
    expect(screen.getByText("Order #TW1 is preparing")).toBeTruthy();
    expect(screen.getByTestId("notif-1").querySelector('[aria-label="unread"]')).toBeTruthy(); expect(screen.getByTestId("notif-2").querySelector('[aria-label="read"]')).toBeTruthy();
    fireEvent.click(screen.getByTestId("notif-1")); expect(open).toHaveBeenCalledWith("TW1");
    fireEvent.click(screen.getByRole("button", { name: /Mark all as read/ })); expect(all).toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("back-home"));
  });
  it("empty state is honest; no mark-all button when everything is read", () => {
    const { rerender } = render(wrap(<NotificationsPage data={{ unread_count: 0, latest: null, items: [] }} onOpenOrder={vi.fn()} onMarkAllRead={vi.fn()} />));
    expect(screen.getByText(/No notifications yet/)).toBeTruthy();
    rerender(wrap(<NotificationsPage data={nd([{ read: true }], 0)} onOpenOrder={vi.fn()} onMarkAllRead={vi.fn()} />));
    expect(screen.queryByRole("button", { name: /Mark all as read/ })).toBeNull();
  });
});
