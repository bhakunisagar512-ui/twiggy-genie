import { useEffect, useState } from "react";
import { Brain, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card } from "@/components/ui/card";
import { api } from "@/services/api";
import { inr } from "@/lib/utils";
import type { Preferences } from "@/types";

/** "What Genie remembers": learned from real orders + what you told Genie. View, edit, or forget everything. */
export function PreferencesCard() {
  const [p, setP] = useState<Preferences | null>(null);
  const [err, setErr] = useState("");
  const [text, setText] = useState("");
  const [kind, setKind] = useState<"likes" | "dislikes">("likes");
  const [confirm, setConfirm] = useState(false);
  useEffect(() => { api.preferences().then(setP).catch(() => setErr("Couldn't load preferences")); }, []);
  const run = (f: Promise<Preferences>) => f.then((r) => { setP(r); setErr(""); }).catch((e) => setErr(e.message));
  const add = () => { const v = text.trim(); if (!v || !p) return; setText(""); run(api.setPreferences({ [kind]: [...p.explicit[kind], v] })); };
  const remove = (k: "likes" | "dislikes", v: string) => p && run(api.setPreferences({ [k]: p.explicit[k].filter((x) => x !== v) }));
  const forget = () => { setConfirm(false); run(api.resetPreferences()); };
  if (!p) return <Card className="p-4 text-sm text-slate-400" data-testid="prefs-card">{err || "Loading what Genie remembers…"}</Card>;
  const L = p.learned;
  const empty = L.orders_considered === 0 && !p.explicit.likes.length && !p.explicit.dislikes.length;
  const chips = (k: "likes" | "dislikes") => p.explicit[k].map((v) => (
    <span key={v} className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-white py-1 pl-3 pr-1 text-sm">{v}
      <button aria-label={`Remove ${v}`} className="flex h-6 w-6 items-center justify-center rounded-full hover:bg-slate-100" onClick={() => remove(k, v)}><X className="h-3.5 w-3.5" /></button></span>));
  return (
    <Card className="space-y-4 p-4 md:p-5" data-testid="prefs-card">
      <div className="flex items-center gap-2"><Brain className="h-5 w-5 text-brand-600" /><h2 className="font-bold">What Genie remembers</h2></div>
      <p className="text-xs text-slate-500">{p.note}</p>
      {err && <div role="alert" className="text-sm text-red-600">{err}</div>}
      {empty ? <p data-testid="prefs-empty" className="text-sm text-slate-500">Nothing yet. Genie learns from the orders you place (cancelled orders never count) and from what you tell it below.</p> : (
        <div className="space-y-2 text-sm" data-testid="prefs-learned">
          {L.cuisines.length > 0 && <div><b>Cuisines:</b> {L.cuisines.map((c) => `${c.cuisine} (${c.orders}×, ${c.strength})`).join(" · ")}</div>}
          {L.restaurants.length > 0 && <div><b>Restaurants:</b> {L.restaurants.map((r) => `${r.name} (${r.orders}×, ${r.strength})`).join(" · ")}</div>}
          {L.dishes.length > 0 && <div><b>Dishes:</b> {L.dishes.map((d) => `${d.name} (${d.times}×)`).join(" · ")}</div>}
          {L.typical_order_total && <div><b>Typical spend:</b> {inr(L.typical_order_total.min)}–{inr(L.typical_order_total.max)} (median {inr(L.typical_order_total.median)})</div>}
          <div className="text-xs text-slate-400">Based on {L.orders_considered} order{L.orders_considered === 1 ? "" : "s"}. One order is only a hint; repeats make it a preference.</div>
        </div>)}
      {p.suggestions.length > 0 && <div className="rounded-xl bg-brand-50/60 p-3 text-sm" data-testid="prefs-suggestions"><b>Ideas for you</b>
        {p.suggestions.map((s) => (<div key={s.dish_id}>{s.dish_name} · {s.restaurant_name} · {inr(s.price)} <span className="text-slate-500">— {s.reason}</span></div>))}</div>}
      <div className="space-y-2">
        <div className="text-sm font-medium">Things you like</div><div className="flex flex-wrap gap-2" data-testid="prefs-likes">{chips("likes")}</div>
        <div className="text-sm font-medium">Things to avoid</div><div className="flex flex-wrap gap-2" data-testid="prefs-dislikes">{chips("dislikes")}</div>
        <div className="flex gap-2">
          <select aria-label="Preference type" value={kind} onChange={(e) => setKind(e.target.value as any)} className="h-11 rounded-xl border border-slate-200 bg-white px-2 text-base md:h-10 md:text-sm"><option value="likes">I like</option><option value="dislikes">Avoid</option></select>
          <Input aria-label="Dish or ingredient" value={text} maxLength={40} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === "Enter" && add()} placeholder="e.g. biryani, mushroom" />
          <Button onClick={add} disabled={!text.trim()}>Add</Button>
        </div>
      </div>
      <div className="border-t border-slate-100 pt-3">
        {!confirm ? <Button variant="outline" onClick={() => setConfirm(true)} data-testid="prefs-reset">Forget everything Genie remembers</Button> : (
          <div className="flex items-center gap-2 text-sm"><span>Clear memory? Your orders stay.</span><Button onClick={forget} data-testid="prefs-reset-confirm">Yes, forget</Button><Button variant="outline" onClick={() => setConfirm(false)}>Cancel</Button></div>)}
      </div>
    </Card>
  );
}
