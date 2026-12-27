import { Bell, Heart, Home, Receipt, User as UserIcon } from "lucide-react";
import { useT } from "@/contexts/AppContext";
import type { Key } from "@/lib/i18n";
import type { View } from "@/lib/route";
import { cn } from "@/lib/utils";

const ITEMS: { v: View; icon: typeof Home; label: Key }[] = [
  { v: "chat", icon: Home, label: "home" }, { v: "orders", icon: Receipt, label: "navOrders" }, { v: "notifications", icon: Bell, label: "navAlerts" },
  { v: "favorites", icon: Heart, label: "navFavs" }, { v: "profile", icon: UserIcon, label: "navProfile" },
];

/** Bottom navigation for small screens (one-handed). Hidden from md up, where the sidebar takes over. */
export function MobileNav({ view, go, unread }: { view: View; go: (v: View) => void; unread: number }) {
  const t = useT();
  return (
    <nav aria-label="Primary" className="flex shrink-0 border-t border-slate-200 bg-white pb-[env(safe-area-inset-bottom)] md:hidden">
      {ITEMS.map(({ v, icon: Icon, label }) => {
        const active = view === v;
        return (
          <button key={v} onClick={() => go(v)} aria-current={active ? "page" : undefined} data-testid={`mnav-${v}`}
            className={cn("relative flex min-h-[56px] min-w-0 flex-1 flex-col items-center justify-center gap-0.5 px-1 text-[11px] font-medium", active ? "text-brand-600" : "text-slate-500")}>
            {active && <span className="absolute inset-x-4 top-0 h-0.5 rounded-b bg-brand-500" />}
            <span className="relative"><Icon className={cn("h-5 w-5", active && "fill-brand-50")} />
              {v === "notifications" && unread > 0 && <span className="absolute -right-2 -top-1.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-brand-500 px-1 text-[10px] font-bold text-white">{unread > 9 ? "9+" : unread}</span>}
            </span>
            <span className="max-w-full truncate">{t(label)}</span>
          </button>);
      })}
    </nav>
  );
}
