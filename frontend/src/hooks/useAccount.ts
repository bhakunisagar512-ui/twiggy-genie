import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/services/api";
import type { FavoritesApi } from "@/contexts/AppContext";
import type { FavoritesData, NotificationsData } from "@/types";

/** Order notifications, polled (no paid push infrastructure). Pauses while the tab is hidden. */
export function useNotifications(intervalMs = 5000) {
  const [data, setData] = useState<NotificationsData | null>(null);
  const refresh = useCallback(() => api.notifications().then(setData).catch(() => {}), []);
  useEffect(() => {
    refresh();
    const t = setInterval(() => { if (document.visibilityState !== "hidden") refresh(); }, intervalMs);
    return () => clearInterval(t);
  }, [refresh, intervalMs]);
  const markRead = useCallback(async (orderId?: string) => { await api.markRead(orderId ? { order_id: orderId } : {}); await refresh(); }, [refresh]);
  return { data, refresh, markRead };
}

export function useFavorites() {
  const [data, setData] = useState<FavoritesData>({ restaurants: [], dishes: [] });
  const refresh = useCallback(() => api.favorites().then(setData).catch(() => {}), []);
  useEffect(() => { refresh(); }, [refresh]);
  const api_: FavoritesApi = useMemo(() => {
    const rs = new Set(data.restaurants.map((r) => r.id)); const ds = new Set(data.dishes.map((d) => d.id));
    return {
      hasRestaurant: (id) => rs.has(id), hasDish: (id) => ds.has(id),
      toggle: (kind, id) => { const on = !(kind === "dish" ? ds.has(id) : rs.has(id)); api.setFavorite(kind, id, on).then(refresh).catch(() => {}); },
    };
  }, [data, refresh]);
  return { data, refresh, api: api_ };
}
