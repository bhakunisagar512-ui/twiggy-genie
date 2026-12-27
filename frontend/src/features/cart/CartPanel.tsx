import { Clock, Minus, Plus, ShoppingBag, Trash2 } from "lucide-react";
import { api } from "@/services/api";
import { inr } from "@/lib/utils";
import type { Cart } from "@/types";

export function CartPanel({ cart, refresh }: { cart: Cart | null; refresh: () => void }) {
  const set = async (id: string, q: number) => { await api.setQty(id, q).catch(() => {}); refresh(); };
  return (
    <aside className="flex h-full flex-col border-l border-slate-100 bg-white">
      <div className="flex items-center gap-2 border-b border-slate-100 p-4 pr-14 font-bold lg:pr-4"><ShoppingBag className="h-4 w-4 text-brand-500" />Your cart</div>
      {!cart?.items.length ? (
        <div className="flex flex-1 flex-col items-center justify-center p-6 text-center text-sm text-slate-400">
          <ShoppingBag className="mb-2 h-8 w-8 text-slate-200" />Nothing here yet.<br />Ask Genie for something tasty.
        </div>
      ) : (
        <>
          <div className="scroll-thin flex-1 space-y-3 overflow-y-auto p-4">
            <div className="text-sm font-semibold">{cart.restaurant_name}</div>
            {cart.items.map((i) => (
              <div key={i.dish_id} className="flex items-center gap-2 animate-fadeUp">
                <div className="min-w-0 flex-1"><div className="truncate text-sm">{i.name}</div><div className="text-xs text-slate-400">{inr(i.unit_price)} each</div></div>
                <div className="flex items-center gap-1 rounded-lg border border-slate-200">
                  <button className="flex h-9 w-9 items-center justify-center hover:bg-slate-50 md:h-7 md:w-7" aria-label="less" onClick={() => set(i.dish_id, i.quantity - 1)}>{i.quantity === 1 ? <Trash2 className="h-3.5 w-3.5" /> : <Minus className="h-3.5 w-3.5" />}</button>
                  <span className="w-5 text-center text-sm">{i.quantity}</span>
                  <button className="flex h-9 w-9 items-center justify-center hover:bg-slate-50 md:h-7 md:w-7" aria-label="more" onClick={() => set(i.dish_id, i.quantity + 1)}><Plus className="h-3.5 w-3.5" /></button>
                </div>
                <div className="w-14 text-right text-sm font-medium">{inr(i.line_total)}</div>
              </div>
            ))}
          </div>
          <div className="space-y-1 border-t border-slate-100 p-4 pb-[max(1rem,env(safe-area-inset-bottom))] text-sm">
            <div className="flex justify-between text-slate-500"><span>Subtotal</span><span>{inr(cart.subtotal)}</span></div>
            <div className="flex justify-between text-slate-500"><span>Delivery</span><span>{cart.delivery_fee ? inr(cart.delivery_fee) : "Free"}</span></div>
            <div className="flex justify-between text-base font-bold"><span>Total</span><span>{inr(cart.total)}</span></div>
            <div className="flex items-center gap-1 pt-1 text-xs text-slate-500"><Clock className="h-3 w-3" />Estimated delivery ~{cart.eta_min} min{cart.budget ? ` · budget ${inr(cart.budget)}` : ""}</div>
            <p className="pt-2 text-xs text-slate-400">Ask Genie to preview your order, then confirm in chat.</p>
          </div>
        </>
      )}
    </aside>
  );
}
