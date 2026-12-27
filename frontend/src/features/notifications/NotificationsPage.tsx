import { Bell, CheckCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/PageHeader";
import { useT } from "@/contexts/AppContext";
import { cn } from "@/lib/utils";
import type { NotificationsData } from "@/types";

const when = (iso: string) => new Date(iso).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

/** Every real order-status notification, newest first. Tapping one opens that order's tracking. */
export function NotificationsPage({ data, onOpenOrder, onMarkAllRead }: { data: NotificationsData | null; onOpenOrder: (orderId: string) => void; onMarkAllRead: () => void }) {
  const t = useT();
  const items = data?.items ?? [];
  return (
    <div className="flex h-full flex-col">
      <PageHeader title={t("notifications")} right={items.some((n) => !n.read) ? (
        <Button variant="ghost" size="sm" onClick={onMarkAllRead} className="shrink-0 px-2 text-brand-700"><CheckCheck className="h-4 w-4" /><span className="hidden sm:inline">{t("markAllRead")}</span><span className="sr-only sm:hidden">{t("markAllRead")}</span></Button>) : undefined} />
      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto p-3 md:p-6">
        {!items.length ? (
          <div className="mt-16 flex flex-col items-center text-center text-slate-400"><Bell className="mb-2 h-10 w-10" /><p className="max-w-xs text-sm">{t("noNotifs")}</p></div>
        ) : (
          <ul className="mx-auto max-w-2xl space-y-2">
            {items.map((n) => (
              <li key={n.id}>
                <button onClick={() => onOpenOrder(n.order_id)} data-testid={`notif-${n.id}`} className="block w-full text-left">
                  <Card className={cn("flex items-start gap-3 p-3 transition hover:border-brand-300", !n.read && "border-brand-200 bg-brand-50/40")}>
                    <span className={cn("mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full", n.read ? "bg-slate-200" : "bg-brand-500")} aria-label={n.read ? "read" : "unread"} />
                    <span className="min-w-0 flex-1"><span className={cn("block break-words text-sm", !n.read && "font-semibold")}>{n.message}</span><span className="text-xs text-slate-400">{when(n.created_at)}</span></span>
                  </Card>
                </button>
              </li>))}
          </ul>)}
      </div>
    </div>
  );
}
