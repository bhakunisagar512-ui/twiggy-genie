import { cn } from "@/lib/utils";
import { LANGUAGE_LABELS } from "@/lib/i18n";
import type { Language } from "@/types";

export function LanguageSwitch({ value, onChange, label }: { value: Language; onChange: (l: Language) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex overflow-hidden rounded-full border border-slate-200 text-xs">
      {(["en", "hi", "auto"] as Language[]).map((l) => (
        <button key={l} role="radio" aria-checked={value === l} onClick={() => value !== l && onChange(l)}
          className={cn("px-2.5 py-1 font-medium", value === l ? "bg-brand-500 text-white" : "bg-white text-slate-600 hover:bg-slate-50")}>{LANGUAGE_LABELS[l]}</button>
      ))}
    </div>
  );
}
