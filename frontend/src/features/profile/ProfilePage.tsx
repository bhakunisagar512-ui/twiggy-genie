import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card } from "@/components/ui/card";
import { api } from "@/services/api";
import { cn } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { LanguageSwitch } from "@/components/LanguageSwitch";
import { useT } from "@/contexts/AppContext";
import { PreferencesCard } from "./PreferencesCard";
import type { Diet, Language, User } from "@/types";

const DIETS: { v: Diet; l: string }[] = [{ v: "veg", l: "Vegetarian" }, { v: "nonveg", l: "Non-veg" }, { v: "jain", l: "Jain" }, { v: "eggetarian", l: "Eggetarian" }];
const ALLERGENS = ["peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish"];
const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];

export function ProfilePage({ user, onSaved }: { user: User; onSaved: (u: User) => void }) {
  const [diet, setDiet] = useState<Diet>(user.diet);
  const [allergens, setAllergens] = useState<string[]>(user.allergens);
  const [budget, setBudget] = useState(user.default_budget?.toString() ?? "");
  const [city, setCity] = useState(user.city);
  const [name, setName] = useState(user.name);
  const [msg, setMsg] = useState("");
  const [language, setLanguage] = useState<Language>(user.language ?? "en");
  const t = useT();
  const toggle = (a: string) => setAllergens((x) => (x.includes(a) ? x.filter((y) => y !== a) : [...x, a]));
  const save = async () => {
    try { onSaved(await api.updateMe({ name, diet, allergens, city, default_budget: budget ? Number(budget) : null, language })); setMsg("Saved ✓"); }
    catch (e: any) { setMsg(e.message); }
  };
  return (
    <div className="flex h-full flex-col">
    <PageHeader title="Profile & preferences" />
    <div className="scroll-thin mx-auto min-h-0 w-full max-w-xl flex-1 space-y-5 overflow-y-auto p-3 md:p-6">
      <Card className="space-y-4 p-4 md:p-5">
        <label className="block text-sm font-medium">Name<Input className="mt-1" value={name} onChange={(e) => setName(e.target.value)} /></label>
        <div><div className="mb-1 text-sm font-medium">Diet</div><div className="flex flex-wrap gap-2">
          {DIETS.map((d) => (<button key={d.v} onClick={() => setDiet(d.v)} className={cn("rounded-full border px-3.5 py-2 text-sm md:px-3 md:py-1", diet === d.v ? "border-brand-500 bg-brand-50 text-brand-700" : "border-slate-200")}>{d.l}</button>))}</div></div>
        <div><div className="mb-1 text-sm font-medium">Allergens (never shown or ordered)</div><div className="flex flex-wrap gap-2">
          {ALLERGENS.map((a) => (<button key={a} onClick={() => toggle(a)} className={cn("rounded-full border px-3.5 py-2 text-sm md:px-3 md:py-1", allergens.includes(a) ? "border-red-400 bg-red-50 text-red-700" : "border-slate-200")}>{a.replace("_", " ")}</button>))}</div></div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="block text-sm font-medium">Delivery city<select value={city} onChange={(e) => setCity(e.target.value)} className="mt-1 h-11 w-full rounded-xl border border-slate-200 bg-white px-3 text-base md:h-10 md:text-sm">{CITIES.map((c) => <option key={c}>{c}</option>)}</select></label>
          <label className="block text-sm font-medium">Default budget (₹)<Input className="mt-1" type="number" min={1} value={budget} onChange={(e) => setBudget(e.target.value)} placeholder="none" /></label>
        </div>
        <div><div className="mb-1 text-sm font-medium">{t("language")}</div><LanguageSwitch value={language} onChange={setLanguage} label={t("language")} />
          <p className="mt-1 text-xs text-slate-500">English · हिन्दी · Auto (follows the language you type or speak)</p></div>
        <div className="text-xs text-slate-500">Address: {user.address ? `${user.address.line1}, ${user.address.city}` : "—"}</div>
        <div className="flex items-center gap-3"><Button onClick={save}>Save preferences</Button><span className="text-sm text-slate-500">{msg}</span></div>
      </Card>
      <PreferencesCard />
    </div></div>
  );
}
