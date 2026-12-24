import { CheckCircle2, Loader2, ShieldAlert } from "lucide-react";
import type { ToolEvent } from "@/types";

export function ToolTrace({ events }: { events: ToolEvent[] }) {
  if (!events.length) return null;
  return (
    <div className="mb-2 space-y-1 rounded-xl border border-slate-100 bg-slate-50 p-2.5 text-xs">
      {events.map((e) => (
        <div key={e.id} className="flex items-start gap-2 animate-fadeUp">
          {!e.done ? <Loader2 className="mt-0.5 h-3.5 w-3.5 animate-spin text-brand-500" />
            : e.ok ? <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 text-emerald-500" /> : <ShieldAlert className="mt-0.5 h-3.5 w-3.5 text-amber-500" />}
          <div className="min-w-0">
            <span className="font-mono font-semibold text-slate-700">{e.tool}</span>
            <span className="ml-2 text-slate-500">{e.done ? e.summary : e.label}</span>
            {e.ms != null && <span className="ml-2 text-slate-300">{e.ms}ms</span>}
          </div>
        </div>
      ))}
    </div>
  );
}
