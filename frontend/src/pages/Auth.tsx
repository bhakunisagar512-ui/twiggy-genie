import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, setToken } from "@/services/api";
import { cn } from "@/lib/utils";
import type { Diet, User } from "@/types";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];

export function Auth({ initial, onAuthed, onBack }: { initial: "login" | "register"; onAuthed: (u: User) => void; onBack: () => void }) {
  const [mode, setMode] = useState(initial);
  const [f, setF] = useState({ email: "", password: "", name: "", diet: "veg" as Diet, city: "Bengaluru" });
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(""); setBusy(true);
    try {
      const r = mode === "login" ? await api.login({ email: f.email, password: f.password }) : await api.register(f);
      setToken(r.token); onAuthed(r.user);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <div className="flex min-h-dvh items-center justify-center bg-gradient-to-b from-brand-50 to-white p-4">
      <form onSubmit={submit} className="w-full max-w-sm space-y-3 rounded-2xl border border-slate-200 bg-white p-5 md:p-6 shadow-xl shadow-brand-500/5 animate-fadeUp">
        <button type="button" onClick={onBack} className="-ml-2 flex h-10 items-center px-2 text-sm text-slate-500 hover:text-slate-700">← Back</button>
        <h2 className="text-xl font-extrabold">{mode === "login" ? "Welcome back" : "Create your account"}</h2>
        {mode === "register" && <Input placeholder="Name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />}
        <Input type="email" required placeholder="Email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
        <Input type="password" required minLength={8} placeholder="Password (min 8 chars)" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
        {mode === "register" && (<>
          <div className="flex flex-wrap gap-2">{(["veg", "nonveg", "jain", "eggetarian"] as Diet[]).map((d) => (
            <button type="button" key={d} onClick={() => setF({ ...f, diet: d })} className={cn("rounded-full border px-3.5 py-2 text-sm md:px-3 md:py-1", f.diet === d ? "border-brand-500 bg-brand-50 text-brand-700" : "border-slate-200")}>{d}</button>))}</div>
          <select value={f.city} onChange={(e) => setF({ ...f, city: e.target.value })} className="h-11 w-full rounded-xl border border-slate-200 bg-white px-3 text-base md:h-10 md:text-sm">{CITIES.map((c) => <option key={c}>{c}</option>)}</select>
        </>)}
        {err && <div className="rounded-lg bg-red-50 p-2 text-sm text-red-700">{err}</div>}
        <Button className="w-full" disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Log in" : "Sign up"}</Button>
        <button type="button" className="min-h-[44px] w-full text-center text-sm text-slate-500 hover:text-brand-600" onClick={() => setMode(mode === "login" ? "register" : "login")}>
          {mode === "login" ? "New here? Create an account" : "Already have an account? Log in"}</button>
      </form>
    </div>
  );
}
