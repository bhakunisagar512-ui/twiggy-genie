import { Clock, Hourglass } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useT } from "@/contexts/AppContext";
import { mmss, useCountdown } from "@/hooks/useCountdown";
import type { Order } from "@/types";

/** Cancel window UI. Shows the countdown while the backend says the order is cancellable, then the waiting state. */
export function CancelCountdown({ order, onCancel, onExpire, busy, compact }: { order: Order; onCancel?: () => void; onExpire?: () => void; busy?: boolean; compact?: boolean }) {
  const t = useT();
  const { remainingMs, totalMs, active } = useCountdown(order, onExpire);
  if (compact) return active ? <span data-testid="countdown-mini" className="text-xs font-semibold text-brand-700">{t("cancelWindowLeft", { t: mmss(remainingMs) })}</span> : null;
  if (active) {
    const pct = Math.min(100, Math.max(0, (remainingMs / totalMs) * 100));
    return (
      <div data-testid="cancel-countdown" className="rounded-2xl border border-brand-200 bg-brand-50/60 p-4 text-center">
        <div className="flex items-center justify-center gap-1.5 text-sm font-medium text-brand-700"><Clock className="h-4 w-4" />{t("cancelWindowText")}</div>
        <div data-testid="countdown-time" role="timer" aria-live="off" className="my-2 font-mono text-5xl font-extrabold tabular-nums text-slate-900">{mmss(remainingMs)}</div>
        <div role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)} className="h-2 overflow-hidden rounded-full bg-brand-100">
          <div className="h-full rounded-full bg-brand-500 transition-[width] duration-300 ease-linear" style={{ width: `${pct}%` }} />
        </div>
        {onCancel && <Button data-testid="cancel-order" variant="outline" size="lg" disabled={busy} onClick={onCancel} className="mt-3 w-full border-red-200 text-red-700 hover:bg-red-50">{t("cancelOrder")}</Button>}
      </div>
    );
  }
  if (order.status === "PLACED" || order.status === "AWAITING_ACCEPTANCE")
    return (
      <div data-testid="awaiting-restaurant" className="flex items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
        <Hourglass className="mt-0.5 h-5 w-5 shrink-0" />
        <div><div className="font-semibold">{t("waitingRestaurant")}</div><div className="text-xs text-amber-800/80">{t("cancelEnded")}</div></div>
      </div>
    );
  return null;
}
