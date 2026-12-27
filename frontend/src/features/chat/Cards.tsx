import { Clock, Flame, Star, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, Badge } from "@/components/ui/card";
import { FavoriteButton } from "@/components/FavoriteButton";
import { inr } from "@/lib/utils";
import type { Preview, Restaurant, ToolEvent } from "@/types";

export function RestaurantCards({ events, onAsk }: { events: ToolEvent[]; onAsk: (t: string) => void }) {
  const search = [...events].reverse().find((e) => e.tool === "search_restaurants" && e.ok);
  const rs: Restaurant[] = search?.data?.restaurants ?? [];
  if (!rs.length) return null;
  return (
    <div className="mt-3 grid gap-2 sm:grid-cols-2">
      {rs.slice(0, 4).map((r) => (
        <Card key={r.id} className="animate-fadeUp p-3">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0"><div className="truncate font-semibold">{r.name}</div><div className="text-xs text-slate-500">{r.cuisine}</div></div>
            <div className="flex items-center gap-1"><Badge className="bg-emerald-50 text-emerald-700"><Star className="mr-1 h-3 w-3" />{r.rating}</Badge><FavoriteButton kind="restaurant" id={r.id} /></div>
          </div>
          <div className="mt-1 flex items-center gap-1 text-xs text-slate-500"><Clock className="h-3 w-3" />{r.eta_min} min · {r.distance_km} km</div>
          <ul className="mt-2 space-y-1">
            {r.top.map((d) => (
              <li key={d.id} className="flex items-center justify-between gap-1 text-sm">
                <span className="flex min-w-0 items-center truncate"><FavoriteButton kind="dish" id={d.id} className="mr-0.5 p-0.5" /><span className="truncate">{d.name}</span> <span className="inline-flex items-center text-xs text-orange-500"><Flame className="h-3 w-3" />{d.spice}</span></span>
                <button className="ml-1 min-h-[40px] shrink-0 rounded-lg bg-brand-50 px-3 text-xs font-semibold text-brand-700 hover:bg-brand-100 md:min-h-0 md:ml-2 md:px-2 md:py-0.5" onClick={() => onAsk(`Add 1 ${d.name} (${d.id}) from ${r.name} to my cart`)}>{inr(d.price)} +</button>
              </li>
            ))}
          </ul>
        </Card>
      ))}
    </div>
  );
}

export function ConfirmCard({ preview, busy, onAsk }: { preview: Preview; busy: boolean; onAsk: (t: string) => void }) {
  return (
    <Card className="mt-3 animate-fadeUp border-brand-200 bg-brand-50/40 p-4">
      <div className="flex items-center gap-2 font-semibold"><ShieldCheck className="h-4 w-4 text-brand-600" />Order preview — {preview.restaurant_name}</div>
      <ul className="mt-2 space-y-1 text-sm">
        {preview.items.map((i) => (<li key={i.dish_id} className="flex justify-between"><span>{i.quantity} × {i.name}</span><span>{inr(i.line_total)}</span></li>))}
      </ul>
      <div className="mt-2 border-t border-brand-100 pt-2 text-sm">
        <div className="flex justify-between text-slate-500"><span>Delivery</span><span>{inr(preview.delivery_fee)}</span></div>
        <div className="flex justify-between font-bold"><span>Total</span><span>{inr(preview.total)}</span></div>
        <div className="text-xs text-slate-500">ETA ~{preview.eta_min} min · {preview.deliver_to}</div>
        {preview.requires_high_value_ack && <div className="mt-1 text-xs font-medium text-amber-700">Over ₹2,000 — you'll be asked to confirm twice.</div>}
      </div>
      <div className="mt-3 flex flex-col gap-2 sm:flex-row">
        <Button disabled={busy} onClick={() => onAsk("yes, place the order")}>Confirm & place order</Button>
        <Button variant="outline" disabled={busy} onClick={() => onAsk("No, don't place it. Let me change something.")}>Change</Button>
      </div>
    </Card>
  );
}
