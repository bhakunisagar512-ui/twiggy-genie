import { createContext, useContext } from "react";
import type { Lang } from "@/lib/i18n";
import { t as translate, type Key } from "@/lib/i18n";

export interface FavoritesApi {
  hasRestaurant: (id: string) => boolean;
  hasDish: (id: string) => boolean;
  toggle: (kind: "restaurant" | "dish", id: string) => void;
}
const noFav: FavoritesApi = { hasRestaurant: () => false, hasDish: () => false, toggle: () => {} };
export const FavoritesContext = createContext<FavoritesApi>(noFav);
export const useFavoritesApi = () => useContext(FavoritesContext);

export const LangContext = createContext<Lang>("en");
export const useLang = () => useContext(LangContext);
export function useT() {
  const lang = useLang();
  return (key: Key, vars?: Record<string, string | number>) => translate(lang, key, vars);
}
