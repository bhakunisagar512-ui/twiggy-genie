import { useCallback, useEffect, useState } from "react";
import { CheckCircle2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { CancelCountdown } from "@/components/CancelCountdown";
import { useT } from "@/contexts/AppContext";
import { useNav } from "@/contexts/NavContext";
import { api } from "@/services/api";
import { inr } from "@/lib/utils";
import type { Order, ToolEvent } from "@/types";

/** Shown right after place_order succeeds. Always re-reads the order from the backend (deadline is server-owned). */
export function OrderPlacedCard({ events }: { events: ToolEvent[] }) {
  const ev = events.find((e) => e.tool === "place_order" && e.ok && e.data);
  const id: string | undefined = ev?.data?.result?.order_id ?? ev?.data?.order_id;
  const t = useT(); const { go } = useNav();
  const [order, setOrder] = useState<Order | null>(ev ? ((ev.data.result ?? ev.data) as Order) : null);
  const [busy, setBusy] = useState(false); const [err, setErr] = useState<string | null>(null);
  const load = useCallback(() => { if (id) api.order(id).then(setOrder).catch(() => {}); }, [id]);
  useEffect(() => { load(); }, [load]);
  // refresh only while the order is still waiting on the window / the restaurant, and slowly
  useEffect(() => {
    if (!id || !order || !["PLACED", "AWAITING_ACCEPTANCE"].includes(order.status)) return;
    const i = setInterval(load, 5000);
    return () => clearInterval(i);
  }, [id, order?.status, load]);
  if (!id || !order) return null;
  const cancel = () => { setBusy(true); setErr(null); api.cancelOrder(id).then(setOrder).catch((e) => { setErr(e?.message ?? t("cancelFailed")); load(); }).finally(() => setBusy(false)); };
  return (
    <Card data-testid="order-placed-card" className="mt-3 animate-fadeUp space-y-3 border-emerald-200 p-4">
      <div className="flex items-center gap-2 font-semibold text-emerald-700"><CheckCircle2 className="h-5 w-5" />{t("orderConfirmed")} <span className="font-mono text-xs font-normal text-slate-400">#{order.order_id}</span></div>
      <div className="flex justify-between gap-2 text-sm"><span className="min-w-0 truncate">{order.restaurant_name}</span><span className="font-semibold">{inr(order.total)}</span></div>
      {order.status === "CANCELLED" ? <div data-testid="placed-cancelled" role="status" className="rounded-xl bg-red-50 p-3 text-sm text-red-700">{t("cancelledOk")}</div>
        : <CancelCountdown order={order} onCancel={cancel} onExpire={load} busy={busy} />}
      {err && <div role="alert" className="text-sm text-red-700">{err}</div>}
      <Button variant="outline" className="w-full sm:w-auto" onClick={() => go("orders", id)}>{t("trackOrder")}</Button>
    </Card>
  );
}
