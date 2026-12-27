import type { ReactNode } from "react";
import { ChevronLeft } from "lucide-react";
import { CartButton } from "@/components/CartButton";
import { useNav } from "@/contexts/NavContext";
import { useT } from "@/contexts/AppContext";

/** Consistent header for every secondary page: "← Home", the page title, optional actions, and the cart where it isn't docked. */
export function PageHeader({ title, right }: { title: string; right?: ReactNode }) {
  const t = useT(); const { go } = useNav();
  return (
    <header className="flex shrink-0 items-center gap-1 border-b border-slate-100 bg-white px-2 py-1.5 md:px-6 md:py-3">
      <button onClick={() => go("chat")} aria-label={t("backHome")} data-testid="back-home"
        className="flex h-11 shrink-0 items-center gap-0.5 rounded-xl pl-1 pr-3 text-sm font-medium text-slate-600 hover:bg-slate-50 md:h-9">
        <ChevronLeft className="h-5 w-5" />{t("home")}
      </button>
      <h1 className="min-w-0 flex-1 truncate px-1 text-lg font-extrabold">{title}</h1>
      {right}
      <CartButton className="lg:hidden" />
    </header>
  );
}
