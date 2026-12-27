import { createContext, useContext } from "react";
import type { View } from "@/lib/route";

export interface NavApi { go: (view: View, orderId?: string | null) => void; cartCount: number; openCart: () => void }
export const NavContext = createContext<NavApi>({ go: () => {}, cartCount: 0, openCart: () => {} });
export const useNav = () => useContext(NavContext);
