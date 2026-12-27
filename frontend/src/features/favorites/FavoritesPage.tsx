import { Heart } from "lucide-react";
import { PageHeader } from "@/components/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge, Card } from "@/components/ui/card";
import { FavoriteButton } from "@/components/FavoriteButton";
import { useT } from "@/contexts/AppContext";
import { inr } from "@/lib/utils";
import type { FavoritesData } from "@/types";

export function FavoritesPage({ data, onAsk }: { data: FavoritesData; onAsk: (text: string) => void }) {
  const t = useT();
  const empty = !data.restaurants.length && !data.dishes.length;
  return (
    <div className="flex h-full flex-col">
    <PageHeader title={t("favTitle")} right={<Heart className="mr-1 h-5 w-5 shrink-0 fill-rose-500 text-rose-500" />} />
    <div className="scroll-thin mx-auto min-h-0 w-full max-w-2xl flex-1 space-y-5 overflow-y-auto p-3 md:p-6">
      {empty && <p className="text-slate-400">{t("favEmpty")}</p>}
      {data.restaurants.length > 0 && (
        <section aria-label={t("favRestaurants")} className="space-y-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">{t("favRestaurants")}</h3>
          {data.restaurants.map((r) => (
            <Card key={r.id} className="flex items-center gap-2 p-3 md:gap-3">
              <FavoriteButton kind="restaurant" id={r.id} />
              <div className="min-w-0 flex-1"><div className="truncate font-semibold">{r.name}</div><div className="text-xs text-slate-500">{r.cuisine} · {r.city} · ★ {r.rating}</div></div>
              {!r.is_open ? <Badge className="bg-slate-100 text-slate-500">{t("closed")}</Badge>
                : <Button size="sm" variant="outline" className="shrink-0" onClick={() => onAsk(`Show me popular dishes from ${r.name} (${r.id}) that suit my profile`)}>{t("orderThis")}</Button>}
            </Card>))}
        </section>)}
      {data.dishes.length > 0 && (
        <section aria-label={t("favDishes")} className="space-y-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">{t("favDishes")}</h3>
          {data.dishes.map((d) => (
            <Card key={d.id} className="flex items-center gap-2 p-3 md:gap-3">
              <FavoriteButton kind="dish" id={d.id} />
              <div className="min-w-0 flex-1"><div className="truncate font-semibold">{d.name}</div><div className="text-xs text-slate-500">{d.restaurant_name} · {inr(d.price)}</div></div>
              {!d.is_open ? <Badge className="bg-slate-100 text-slate-500">{t("closed")}</Badge>
                : !d.safe_for_you ? <Badge className="bg-red-50 text-red-700" title={d.unsafe_reason ?? ""}>{t("notSafe")}</Badge>
                : <Button size="sm" className="shrink-0" onClick={() => onAsk(`Add 1 ${d.name} (${d.id}) from ${d.restaurant_name} to my cart and show me the preview`)}>{t("orderThis")}</Button>}
            </Card>))}
        </section>)}
    </div></div>
  );
}
