import { useEffect, useState } from "react";
import { Check, PackageSearch } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge, Card } from "@/components/ui/card";
import { api } from "@/services/api";
import { cn, inr } from "@/lib/utils";
import type { Order } from "@/types";

const STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];

export function OrdersPage({ version }: { version: number }) {
  const [orders, setOrders] = useState<Order[] | null>(null);
  const load = () => api.orders().then(setOrders).catch(() => setOrders([]));
  useEffect(() => { load(); const t = setInterval(load, 4000); return () => clearInterval(t); }, [version]);
  if (!orders) return <div className="p-8 text-slate-400">Loading orders…</div>;
  if (!orders.length) return (<div className="flex h-full flex-col items-center justify-center text-slate-400"><PackageSearch className="mb-2 h-10 w-10" />No orders yet. Ask Genie to order something!</div>);
  return (
    <div className="scroll-thin mx-auto h-full max-w-2xl space-y-4 overflow-y-auto p-6">
      <h2 className="text-xl font-extrabold">Your orders</h2>
      {orders.map((o) => (
        <Card key={o.order_id} className="animate-fadeUp p-4">
          <div className="flex items-center justify-between">
            <div><div className="font-semibold">{o.restaurant_name}</div><div className="font-mono text-xs text-slate-400">{o.order_id}</div></div>
            <Badge className={cn(o.status === "DELIVERED" && "bg-emerald-50 text-emerald-700", o.status === "CANCELLED" && "bg-red-50 text-red-700", !["DELIVERED", "CANCELLED"].includes(o.status) && "bg-brand-50 text-brand-700")}>{o.status.replace(/_/g, " ")}</Badge>
          </div>
          <div className="mt-2 text-sm text-slate-600">{o.items.map((i) => `${i.quantity}× ${i.name}`).join(", ")}</div>
          <div className="mt-1 text-sm font-semibold">{inr(o.total)}{o.eta_remaining_min != null && <span className="ml-2 font-normal text-slate-400">~{o.eta_remaining_min} min left</span>}</div>
          {o.status !== "CANCELLED" && (
            <div className="mt-3 flex items-center">
              {STEPS.map((s, i) => { const reached = STEPS.indexOf(o.status) >= i; return (
                <div key={s} className="flex flex-1 items-center">
                  <div className={cn("flex h-5 w-5 items-center justify-center rounded-full text-white", reached ? "bg-brand-500" : "bg-slate-200")}>{reached && <Check className="h-3 w-3" />}</div>
                  {i < STEPS.length - 1 && <div className={cn("h-0.5 flex-1", STEPS.indexOf(o.status) > i ? "bg-brand-500" : "bg-slate-200")} />}
                </div>); })}
            </div>
          )}
          {["PLACED", "ACCEPTED"].includes(o.status) && <Button variant="outline" size="sm" className="mt-3" onClick={() => api.cancelOrder(o.order_id).then(load)}>Cancel order</Button>}
        </Card>
      ))}
    </div>
  );
}
