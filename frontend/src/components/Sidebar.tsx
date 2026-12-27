import { Bell, Heart, MessageSquarePlus, Receipt, User as UserIcon, LogOut, Trash2, Zap, MessageSquare } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useT } from "@/contexts/AppContext";
import { cn } from "@/lib/utils";
import type { NotificationsData, User } from "@/types";

export type View = "chat" | "orders" | "favorites" | "profile";
interface Props { user: User; view: View; setView: (v: View) => void; conversations: { id: string; title: string }[]; activeId: string | null; onNew: () => void; onOpen: (id: string) => void; onDelete: (id: string) => void; onLogout: () => void; notifications?: NotificationsData | null; onOpenNotifications?: () => void }

export function Sidebar({ user, view, setView, conversations, activeId, onNew, onOpen, onDelete, onLogout, notifications, onOpenNotifications }: Props) {
  const t = useT();
  const nav = (v: View, Icon: typeof Receipt, label: string) => (
    <button onClick={() => setView(v)} className={cn("flex w-full items-center gap-2 rounded-xl px-3 py-2 text-sm font-medium", view === v ? "bg-brand-50 text-brand-700" : "hover:bg-slate-50")}><Icon className="h-4 w-4" />{label}</button>);
  const unread = notifications?.unread_count ?? 0;
  return (
    <aside className="flex h-full w-64 shrink-0 flex-col border-r border-slate-100 bg-white">
      <div className="flex items-center gap-2 p-4 text-lg font-extrabold"><span className="flex h-7 w-7 items-center justify-center rounded-lg bg-brand-500 text-white"><Zap className="h-4 w-4" /></span>Twiggy <span className="text-brand-500">Genie</span></div>
      <div className="px-3"><Button className="w-full" onClick={() => { onNew(); setView("chat"); }}><MessageSquarePlus className="h-4 w-4" />{t("newConv")}</Button></div>
      <div className="scroll-thin mt-3 flex-1 space-y-0.5 overflow-y-auto px-3">
        <div className="px-2 pb-1 text-xs font-semibold uppercase tracking-wide text-slate-400">{t("history")}</div>
        {conversations.length === 0 && <div className="px-2 text-sm text-slate-400">{t("noConvs")}</div>}
        {conversations.map((c) => (
          <div key={c.id} className={cn("group flex items-center rounded-lg pr-1", activeId === c.id && view === "chat" ? "bg-slate-100" : "hover:bg-slate-50")}>
            <button className="flex min-w-0 flex-1 items-center gap-2 px-2 py-1.5 text-left text-sm" onClick={() => { onOpen(c.id); setView("chat"); }}><MessageSquare className="h-3.5 w-3.5 shrink-0 text-slate-400" /><span className="truncate">{c.title}</span></button>
            <button className="hidden p-1 text-slate-400 hover:text-red-500 group-hover:block" aria-label="Delete" onClick={() => onDelete(c.id)}><Trash2 className="h-3.5 w-3.5" /></button>
          </div>))}
      </div>
      <div className="space-y-1 border-t border-slate-100 p-3">
        <button data-testid="notif-tag" onClick={onOpenNotifications ?? (() => setView("orders"))}
          className={cn("block w-full rounded-xl border px-3 py-2 text-left", unread ? "border-brand-200 bg-brand-50" : "border-slate-100 bg-slate-50")}>
          <span className="flex items-center gap-2 text-xs font-semibold"><Bell className={cn("h-3.5 w-3.5", unread ? "text-brand-600" : "text-slate-400")} />{t("notifTag", { n: unread })}</span>
          <span className="mt-0.5 block truncate text-xs text-slate-500">{notifications?.latest?.message ?? t("notifNone")}</span>
        </button>
        {nav("orders", Receipt, t("orders"))}{nav("favorites", Heart, t("favorites"))}{nav("profile", UserIcon, t("profile"))}
        <div className="flex items-center justify-between px-3 pt-2 text-xs text-slate-500"><span className="truncate">{user.name || user.email}<br /><span className="text-slate-400">{user.diet} · {user.city}</span></span>
          <button onClick={onLogout} aria-label="Log out" className="p-1 hover:text-red-500"><LogOut className="h-4 w-4" /></button></div>
      </div>
    </aside>
  );
}
