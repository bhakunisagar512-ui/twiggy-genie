import { Check, X } from "lucide-react";
import { useLang, useT } from "@/contexts/AppContext";
import { t as tr, type Key } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import type { Order } from "@/types";

export const STEPS = ["PLACED", "AWAITING_ACCEPTANCE", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"] as const;
/** Orders placed before the cancellation window existed have no deadline and use the old ACCEPTED step. */
export const LEGACY_STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"] as const;
const time = (iso?: string) => (iso ? new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "");

/** Vertical tracking timeline built only from the order's real status history. */
export function OrderTimeline({ order }: { order: Order }) {
  const lang = useLang(); const t = useT();
  const at = Object.fromEntries(order.history.map((h) => [h.status, h.at]));
  const STEPS_ = order.cancellation_deadline ? STEPS : LEGACY_STEPS;
  if (order.status === "CANCELLED") {
    const reached = STEPS_.filter((s) => at[s]);
    return (
      <ol data-testid="timeline" aria-label="Order tracking" className="space-y-3">
        {reached.map((s) => (<Row key={s} done label={tr(lang, s as Key)} at={time(at[s])} />))}
        <li className="flex items-center gap-3 text-sm font-semibold text-red-700"><span className="flex h-6 w-6 items-center justify-center rounded-full bg-red-500 text-white"><X className="h-3.5 w-3.5" /></span>
          <span>{t("orderCancelled")}</span><span className="ml-auto text-xs font-normal text-slate-400">{time(at.CANCELLED)}</span></li>
      </ol>
    );
  }
  const idx = (STEPS_ as readonly string[]).indexOf(order.status);
  return (
    <ol data-testid="timeline" aria-label="Order tracking" className="space-y-3">
      {STEPS_.map((s, i) => (<Row key={s} done={i <= idx} current={i === idx && s !== "DELIVERED"} label={tr(lang, s as Key)} at={time(at[s])} last={i === STEPS_.length - 1} />))}
    </ol>
  );
}

function Row({ done, current, label, at }: { done: boolean; current?: boolean; label: string; at: string; last?: boolean }) {
  return (
    <li data-done={done} aria-current={current ? "step" : undefined} className={cn("flex items-center gap-3 text-sm", done ? "font-medium text-slate-900" : "text-slate-400")}>
      <span className={cn("flex h-6 w-6 items-center justify-center rounded-full text-white", done ? "bg-brand-500" : "bg-slate-200", current && "ring-4 ring-brand-100")}>{done && <Check className="h-3.5 w-3.5" />}</span>
      <span>{label}</span><span className="ml-auto text-xs font-normal text-slate-400">{at}</span>
    </li>
  );
}
