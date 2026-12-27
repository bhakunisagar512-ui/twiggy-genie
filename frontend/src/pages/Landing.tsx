import { ShieldCheck, Sparkles, Plug, Zap } from "lucide-react";
import { Button } from "@/components/ui/button";

export function Landing({ onStart }: { onStart: (mode: "login" | "register") => void }) {
  const feats = [
    { i: Sparkles, t: "Just say it", d: "“Something spicy under ₹300, no peanuts, I'm vegetarian.” Genie finds, filters and builds the cart." },
    { i: ShieldCheck, t: "Safe by construction", d: "Diet, allergen, budget and confirmation rules are enforced by the backend — not by a prompt." },
    { i: Plug, t: "Works in any assistant", d: "The same MCP tools power Claude, ChatGPT and Cursor. Bring your own AI." },
  ];
  return (
    <div className="min-h-dvh bg-gradient-to-b from-brand-50 to-white">
      <header className="mx-auto flex max-w-6xl items-center justify-between gap-2 p-4 md:p-5">
        <div className="flex items-center gap-2 text-lg font-extrabold"><span className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-500 text-white"><Zap className="h-4 w-4" /></span>Twiggy <span className="text-brand-500">Genie</span></div>
        <div className="flex gap-2"><Button variant="ghost" onClick={() => onStart("login")}>Log in</Button><Button className="hidden sm:inline-flex" onClick={() => onStart("register")}>Get started</Button></div>
      </header>
      <main className="mx-auto max-w-4xl px-4 pb-16 pt-10 text-center md:px-5 md:pb-20 md:pt-16">
        <h1 className="text-3xl font-extrabold tracking-tight sm:text-4xl md:text-6xl">Order dinner by <span className="text-brand-500">asking</span>.</h1>
        <p className="mx-auto mt-5 max-w-2xl text-base text-slate-600 md:text-lg">Twiggy Genie is an AI food-ordering agent that understands what you want, respects what you can't eat, and never places an order without your explicit yes.</p>
        <div className="mt-8 flex flex-col justify-center gap-3 sm:flex-row"><Button size="lg" onClick={() => onStart("register")}>Start ordering</Button><Button size="lg" variant="outline" onClick={() => onStart("login")}>I have an account</Button></div>
        <div className="mx-auto mt-10 max-w-xl rounded-2xl md:mt-14 border border-slate-200 bg-white p-4 text-left shadow-xl shadow-brand-500/5">
          <div className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-brand-500 px-4 py-2 text-sm text-white">Order something spicy under ₹300 that arrives in 30 min, no peanuts, I'm veg.</div>
          <div className="mt-3 rounded-xl bg-slate-50 p-2.5 text-xs text-slate-500">✓ search_restaurants — Found 6 restaurants<br />✓ add_to_cart — Cart: 1 item, ₹117<br />✓ preview_order — awaiting your confirmation</div>
          <div className="mt-2 text-sm">Pav Bhaji (spice 3) · ₹92 + ₹25 delivery = <b>₹117</b>. Shall I place it?</div>
        </div>
        <div className="mt-14 grid gap-4 text-left md:grid-cols-3">
          {feats.map((f) => (<div key={f.t} className="rounded-2xl border border-slate-100 bg-white p-5 shadow-sm"><f.i className="h-5 w-5 text-brand-500" /><div className="mt-3 font-bold">{f.t}</div><p className="mt-1 text-sm text-slate-500">{f.d}</p></div>))}
        </div>
      </main>
    </div>
  );
}
