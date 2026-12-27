import { useEffect, useMemo, useState } from "react";
import type { Order } from "@/types";

export interface Countdown { remainingMs: number; totalMs: number; active: boolean }

/**
 * Remaining cancellation time, derived ONLY from the backend: deadline minus the *server's* clock.
 * The server's clock is tracked as (server_time - moment we received it) so a wrong device clock or a refresh
 * cannot change the answer. The local timer merely re-renders; it never decides eligibility.
 */
export function useCountdown(order: Pick<Order, "status" | "cancellation_deadline" | "server_time" | "placed_at"> | null | undefined, onExpire?: () => void): Countdown {
  const dl = order?.cancellation_deadline ? Date.parse(order.cancellation_deadline) : NaN;
  const offset = useMemo(() => (order?.server_time ? Date.parse(order.server_time) - Date.now() : 0), [order?.server_time]); // eslint-disable-line react-hooks/exhaustive-deps
  const live = order?.status === "PLACED" && !Number.isNaN(dl);
  const calc = () => (live ? Math.max(0, dl - (Date.now() + offset)) : 0);
  const [remainingMs, set] = useState(calc);
  useEffect(() => {
    set(calc());
    if (!live) return;
    let fired = false;
    const i = setInterval(() => {
      const r = calc();
      set(r);
      if (r <= 0 && !fired) { fired = true; onExpire?.(); }
    }, 250);
    return () => clearInterval(i);
  }, [live, dl, offset]); // eslint-disable-line react-hooks/exhaustive-deps
  const placed = order ? Date.parse(order.placed_at) : NaN;
  const totalMs = !Number.isNaN(dl) && !Number.isNaN(placed) ? Math.max(1, dl - placed) : 180000;
  return { remainingMs, totalMs, active: live && remainingMs > 0 };
}

export const mmss = (ms: number) => {
  const s = Math.ceil(ms / 1000);
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
};
