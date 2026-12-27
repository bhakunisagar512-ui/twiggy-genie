import { useEffect, useState } from "react";
import { RotateCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useT } from "@/contexts/AppContext";
import { api } from "@/services/api";
import { inr } from "@/lib/utils";
import type { Recommendation } from "@/types";

/** Proactive "usual order" suggestion built from real order history. Never orders by itself: it only asks Genie,
 *  which previews through the normal cart flow and waits for an explicit yes. */
export function UsualCard({ onAsk, load = api.recommendations }: { onAsk: (t: string) => void; load?: () => Promise<Recommendation> }) {
  const t = useT();
  const [rec, setRec] = useState<Recommendation | null>(null);
  useEffect(() => { load().then(setRec).catch(() => {}); }, []);
  const u = rec?.usual;
  if (!u) return null;
  return (
    <Card data-testid="usual-card" className="mx-auto mt-6 max-w-xl animate-fadeUp border-brand-200 bg-brand-50/40 p-4 text-left">
      <div className="flex items-center gap-2 font-semibold"><RotateCw className="h-4 w-4 text-brand-600" />{t("usualQ")}</div>
      <div className="mt-2 text-sm text-slate-700"><span className="font-medium">{u.restaurant_name}</span>
        <ul className="mt-1 space-y-0.5 text-slate-600">{u.items.map((i) => (<li key={i.dish_id}>{i.quantity} × {i.name} <span className="text-slate-400">{inr(i.unit_price)}</span></li>))}</ul>
        <div className="mt-1 text-xs text-slate-500">{inr(u.total)}{u.times_ordered > 1 ? ` · ${u.times_ordered}×` : ""}</div>
        {u.skipped.length > 0 && <div className="mt-1 text-xs text-amber-700">Skipped: {u.skipped.map((s) => s.name).join(", ")}</div>}
      </div>
      <Button className="mt-3" size="sm" onClick={() => onAsk(t("usualAsk") + ` — ${u.restaurant_name}`)}>{t("usualYes")}</Button>
    </Card>
  );
}
