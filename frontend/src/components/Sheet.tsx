import { useEffect, type ReactNode } from "react";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";

/** Slide-over panel (cart / conversation history) for small screens: backdrop, Esc and ✕ close it. */
export function Sheet({ open, onClose, side, title, closeLabel, children, className }: { open: boolean; onClose: () => void; side: "left" | "right"; title: string; closeLabel: string; children: ReactNode; className?: string }) {
  useEffect(() => {
    if (!open) return;
    const on = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-40" role="dialog" aria-modal="true" aria-label={title}>
      <div className="absolute inset-0 bg-slate-900/40 animate-fadeUp" onClick={onClose} data-testid="sheet-backdrop" />
      <div className={cn("absolute inset-y-0 flex w-[88vw] max-w-sm flex-col bg-white shadow-2xl", side === "left" ? "left-0" : "right-0", className)}>
        <button onClick={onClose} aria-label={closeLabel} className="absolute right-2 top-2 z-10 flex h-10 w-10 items-center justify-center rounded-xl text-slate-500 hover:bg-slate-100"><X className="h-5 w-5" /></button>
        <div className="min-h-0 flex-1 pt-0">{children}</div>
      </div>
    </div>
  );
}
