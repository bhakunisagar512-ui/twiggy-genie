import { useEffect, useRef, useState } from "react";
import { streamOrders } from "@/services/api";
import type { Order } from "@/types";

export type LiveState = "connecting" | "live" | "polling";

/** Subscribes to server-pushed order updates. Reconnects with backoff, resumes from the last event id (no missed or
 *  duplicated events) and reports "polling" while disconnected so the caller can fall back to its normal polling.
 *  The connection is aborted when the component unmounts or `enabled` turns false. */
export function useLiveOrders(onOrders: (orders: Order[], kind: "snapshot" | "update") => void, enabled = true): LiveState {
  const [state, setState] = useState<LiveState>("connecting");
  const cb = useRef(onOrders); cb.current = onOrders;
  useEffect(() => {
    if (!enabled || typeof fetch === "undefined") { setState("polling"); return; }
    const ctl = new AbortController(); let lastId: number | null = null; let delay = 1000; let timer: any;
    const run = async () => {
      while (!ctl.signal.aborted) {
        try {
          await streamOrders((ev, data, id) => {
            if (ev === "snapshot") { setState("live"); delay = 1000; cb.current(data.orders ?? [], "snapshot"); }
            else if (ev === "status") {
              if (id != null && lastId != null && id <= lastId) return;      // duplicate after a reconnect
              if (data.order) cb.current([data.order], "update");
            }
            if (id != null) lastId = Math.max(lastId ?? 0, id);
          }, lastId, ctl.signal);
        } catch { /* unavailable or dropped: fall through to backoff */ }
        if (ctl.signal.aborted) return;
        setState("polling");
        await new Promise((r) => { timer = setTimeout(r, delay); }); delay = Math.min(delay * 2, 15000);
      }
    };
    run();
    return () => { ctl.abort(); clearTimeout(timer); };
  }, [enabled]);
  return state;
}
