import { Heart } from "lucide-react";
import { useFavoritesApi, useT } from "@/contexts/AppContext";
import { cn } from "@/lib/utils";

export function FavoriteButton({ kind, id, className }: { kind: "restaurant" | "dish"; id: string; className?: string }) {
  const fav = useFavoritesApi(); const t = useT();
  const on = kind === "dish" ? fav.hasDish(id) : fav.hasRestaurant(id);
  return (
    <button type="button" aria-pressed={on} aria-label={on ? t("favRemove") : t("favAdd")} title={on ? t("favRemove") : t("favAdd")}
      onClick={() => fav.toggle(kind, id)} className={cn("flex h-10 w-10 shrink-0 items-center justify-center rounded-full hover:bg-rose-50 md:h-8 md:w-8", className)}>
      <Heart className={cn("h-4 w-4", on ? "fill-rose-500 text-rose-500" : "text-slate-400")} />
    </button>
  );
}
