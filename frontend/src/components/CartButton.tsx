import { ShoppingBag } from "lucide-react";
import { useNav } from "@/contexts/NavContext";
import { useT } from "@/contexts/AppContext";
import { cn } from "@/lib/utils";

export function CartButton({ className }: { className?: string }) {
  const t = useT(); const { cartCount, openCart } = useNav();
  return (
    <button onClick={openCart} aria-label={`${t("openCart")}${cartCount ? ` (${cartCount})` : ""}`} data-testid="cart-button"
      className={cn("relative flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-slate-600 hover:bg-slate-50 md:h-9 md:w-9", className)}>
      <ShoppingBag className="h-5 w-5" />
      {cartCount > 0 && <span className="absolute right-0.5 top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-brand-500 px-1 text-[10px] font-bold text-white">{cartCount}</span>}
    </button>
  );
}
