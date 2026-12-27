import { useEffect, useState } from "react";
import { ChevronLeft, PackageSearch } from "lucide-react";
import { Badge, Card } from "@/components/ui/card";
import { PageHeader } from "@/components/PageHeader";
import { CancelCountdown } from "@/components/CancelCountdown";
import { useLang, useT } from "@/contexts/AppContext";
import { api } from "@/services/api";
import { useLiveOrders } from "@/hooks/useLiveOrders";
import { t as tr, type Key } from "@/lib/i18n";
import { cn, inr } from "@/lib/utils";
import type { NotificationsData, Order } from "@/types";
import { OrderTimeline } from "./OrderTimeline";

interface Props { version: number; notifications?: NotificationsData | null; onRead?: (orderId: string) => void; focusOrderId?: string | null;
  /** Controlled selection (URL-driven). Omit for internal state. */ orderId?: string | null; onSelect?: (orderId: string | null) => void }

export function OrdersPage({ version, notifications, onRead, focusOrderId, orderId, onSelect }: Props) {
  const t = useT(); const lang = useLang();
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [local, setLocal] = useState<string | null>(focusOrderId ?? null);
  const controlled = onSelect !== undefined;
  const selected = controlled ? orderId ?? null : local;
  const setSelected = (id: string | null) => (controlled ? onSelect!(id) : setLocal(id));
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const load = () => api.orders().then(setOrders).catch(() => setOrders((o) => o ?? []));
  // Server-pushed updates (SSE). Polling stays as the fallback: fast while the stream is down, a slow safety net while it is up.
  const merge = (incoming: Order[]) => setOrders((prev) => {
    const map = new Map((prev ?? []).map((o) => [o.order_id, o]));
    incoming.forEach((o) => map.set(o.order_id, o));
    return [...map.values()].sort((x, y) => y.placed_at.localeCompare(x.placed_at));
  });
  const live = useLiveOrders((os) => merge(os));
  useEffect(() => { load(); const i = setInterval(load, live === "live" ? 60000 : 4000); return () => clearInterval(i); }, [version, live]);
  useEffect(() => { if (!controlled && focusOrderId) setLocal(focusOrderId); }, [focusOrderId]);
  const doCancel = (id: string) => {
    setBusy(true); setNote(null);
    api.cancelOrder(id).then(() => setNote({ ok: true, text: t("cancelledOk") }))
      .catch((e) => setNote({ ok: false, text: `${t("cancelFailed")}: ${e?.message ?? ""}` }))
      .finally(() => { setBusy(false); load(); });
  };
  useEffect(() => { setNote(null); }, [selected]);
  const unreadFor = (id: string) => (notifications?.items ?? []).filter((n) => n.order_id === id && !n.read).length;
  // opening an order's tracking view marks its notifications read; new updates arriving while it's open are read too
  const sel = orders?.find((o) => o.order_id === selected) ?? null;
  const selUnread = sel ? unreadFor(sel.order_id) : 0;
  useEffect(() => { if (sel && selUnread > 0) onRead?.(sel.order_id); }, [sel?.order_id, selUnread]);

  const liveTag = <span data-testid="live-indicator" data-state={live} className={cn("mr-2 inline-flex items-center gap-1 text-xs font-medium", live === "live" ? "text-emerald-600" : "text-slate-400")}><span className={cn("h-2 w-2 rounded-full", live === "live" ? "bg-emerald-500" : "bg-slate-300")} />{live === "live" ? "Live" : "Updating…"}</span>;
  const shell = (body: React.ReactNode) => (<div className="flex h-full flex-col"><PageHeader title={sel ? t("orderTracking") : t("yourOrders")} right={liveTag} /><div className="min-h-0 flex-1">{body}</div></div>);
  if (!orders) return shell(<div className="p-8 text-slate-400">Loading orders…</div>);
  if (!orders.length) return shell(<div className="flex h-full flex-col items-center justify-center px-6 text-center text-slate-400"><PackageSearch className="mb-2 h-10 w-10" />{t("noOrders")}</div>);
  const groups: [Key, Order[]][] = [
    ["active", orders.filter((o) => !["DELIVERED", "CANCELLED"].includes(o.status))],
    ["delivered", orders.filter((o) => o.status === "DELIVERED")],
    ["cancelled", orders.filter((o) => o.status === "CANCELLED")],
  ];
  const badge = (s: string) => <Badge className={cn(s === "DELIVERED" && "bg-emerald-50 text-emerald-700", s === "CANCELLED" && "bg-red-50 text-red-700", !["DELIVERED", "CANCELLED"].includes(s) && "bg-brand-50 text-brand-700")}>{tr(lang, s as Key)}</Badge>;

  return shell(
    <div className="grid h-full grid-cols-1 md:grid-cols-[minmax(280px,360px)_1fr]">
      <div className={cn("scroll-thin min-h-0 space-y-4 overflow-y-auto border-r border-slate-100 p-3 md:p-4", sel && "hidden md:block")}>
        {groups.map(([key, list]) => list.length > 0 && (
          <section key={key} aria-label={t(key)} className="space-y-2">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">{t(key)} · {list.length}</h3>
            {list.map((o) => (
              <button key={o.order_id} data-testid={`order-${o.order_id}`} onClick={() => setSelected(o.order_id)} className="block w-full text-left">
                <Card className={cn("p-3 transition hover:border-brand-300", selected === o.order_id && "border-brand-500 bg-brand-50/40")}>
                  <div className="flex items-center justify-between gap-2">
                    <div className="min-w-0"><div className="truncate font-semibold">{o.restaurant_name}</div><div className="font-mono text-xs text-slate-400">#{o.order_id}</div></div>
                    <div className="flex items-center gap-2">{unreadFor(o.order_id) > 0 && <span aria-label="unread updates" className="h-2 w-2 rounded-full bg-brand-500" />}{badge(o.status)}</div>
                  </div>
                  <div className="mt-1 truncate text-xs text-slate-500">{o.items.map((i) => `${i.quantity}× ${i.name}`).join(", ")}</div>
                  <div className="mt-1 flex items-center justify-between gap-2"><span className="text-sm font-semibold">{inr(o.total)}</span><CancelCountdown order={o} compact /></div>
                </Card>
              </button>))}
          </section>))}
      </div>
      <div className={cn("scroll-thin min-h-0 overflow-y-auto p-3 md:p-6", !sel && "hidden md:block")}>
        {!sel ? <div className="mt-24 text-center text-slate-400">{t("pickOrder")}</div> : (
          <div className="mx-auto max-w-lg animate-fadeUp space-y-4" data-testid="order-detail">
            <button className="flex h-11 items-center gap-1 text-sm font-medium text-slate-500 md:hidden" onClick={() => setSelected(null)}><ChevronLeft className="h-4 w-4" />{t("backToOrders")}</button>
            <div className="flex items-start justify-between"><div><h2 className="min-w-0 break-words text-xl font-extrabold">{sel.restaurant_name}</h2><div className="font-mono text-xs text-slate-400">#{sel.order_id}</div></div>{badge(sel.status)}</div>
            {note && <div role="status" data-testid="cancel-note" className={cn("rounded-xl p-3 text-sm", note.ok ? "bg-emerald-50 text-emerald-800" : "bg-red-50 text-red-700")}>{note.text}</div>}
            <CancelCountdown order={sel} onCancel={() => doCancel(sel.order_id)} onExpire={load} busy={busy} />
            <Card className="p-4"><OrderTimeline order={sel} />
              {sel.accepted_at && <div data-testid="accepted-at" className="mt-3 border-t border-slate-100 pt-2 text-xs text-slate-500">{t("acceptedAt", { t: new Date(sel.accepted_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) })}</div>}
            </Card>
            <Card className="space-y-1 p-4 text-sm">
              {sel.items.map((i, k) => (<div key={k} className="flex justify-between"><span>{i.quantity} × {i.name}</span><span>{inr(i.unit_price * i.quantity)}</span></div>))}
              <div className="flex justify-between border-t border-slate-100 pt-1 text-slate-500"><span>Delivery</span><span>{inr(sel.delivery_fee)}</span></div>
              <div className="flex justify-between font-bold"><span>Total</span><span>{inr(sel.total)}</span></div>
              {sel.eta_remaining_min != null && <div className="text-xs text-slate-400">{t("minLeft", { n: sel.eta_remaining_min })}</div>}
            </Card>
          </div>)}
      </div>
    </div>);
}
