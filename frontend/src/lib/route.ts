import { useCallback, useEffect, useState } from "react";

/** Tiny hash router (no dependency): #/ (Home), #/orders[/<id>], #/favorites, #/notifications, #/profile.
 *  Each navigation pushes a history entry, so the browser Back button behaves as expected. */
export type View = "chat" | "orders" | "favorites" | "notifications" | "profile";
export interface Route { view: View; orderId: string | null }
const SECONDARY: View[] = ["orders", "favorites", "notifications", "profile"];

export function parseHash(hash: string): Route {
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  const v = parts[0] as View;
  if (!SECONDARY.includes(v)) return { view: "chat", orderId: null };
  return { view: v, orderId: v === "orders" && parts[1] ? decodeURIComponent(parts[1]) : null };
}
export const toHash = (view: View, orderId: string | null = null) =>
  view === "chat" ? "#/" : `#/${view}${view === "orders" && orderId ? "/" + encodeURIComponent(orderId) : ""}`;

export function useRoute() {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash));
  useEffect(() => {
    const on = () => setRoute(parseHash(window.location.hash));
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const go = useCallback((view: View, orderId: string | null = null) => {
    const cur = parseHash(window.location.hash);
    if (cur.view === view && cur.orderId === (view === "orders" ? orderId : null)) return;   // already there: no duplicate history entry
    window.location.hash = toHash(view, orderId);
  }, []);
  return { ...route, go };
}
