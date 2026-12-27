"""Repeat-order recommendations computed from the user's REAL order history (no LLM).

Cancelled orders never count. A suggested "usual" is only offered if it can be ordered right now:
restaurant open, every dish still exists and passes the user's CURRENT diet/allergen rules (unsafe items
are dropped and reported), and the total at CURRENT prices fits the user's budget."""
from collections import Counter
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import Dish, Order, Restaurant, User
from . import guardrails, preferences
from .cart import delivery_fee

PROMPT = "Would you like to order your usual?"


def _history(db: Session, user: User, limit: int = 100) -> list[Order]:
    return list(db.scalars(select(Order).where(Order.user_id == user.id, Order.status != "CANCELLED")
                           .order_by(Order.created_at.desc()).limit(limit)))


def _basket(db: Session, user: User, order: Order, budget: int | None):
    """Rebuild one past order at today's prices. Returns (basket|None, reason|None)."""
    r = db.get(Restaurant, order.restaurant_id)
    if not r.is_open:
        return None, f"{r.name} is closed right now"
    items, skipped = [], []
    dl = preferences.dislikes(db, user)
    for oi in order.items:
        d = db.get(Dish, oi.dish_id)
        if d is None or d.restaurant_id != r.id:
            skipped.append({"name": oi.name, "reason": "no longer on the menu"})
            continue
        if preferences.is_disliked(d.name, dl):
            skipped.append({"name": oi.name, "reason": "you said you dislike this"})
            continue
        v = guardrails.check_dish(user.diet, user.allergens, d)
        if not v.ok:
            skipped.append({"name": oi.name, "reason": "not safe for your current profile"})
            continue
        items.append({"dish_id": d.id, "name": d.name, "quantity": oi.quantity, "unit_price": d.price})
    if not items:
        return None, f"None of the items from your last {r.name} order can be ordered now"
    sub = sum(i["unit_price"] * i["quantity"] for i in items)
    fee = delivery_fee(sub)
    total = sub + fee
    if budget is not None and total > budget:
        return None, f"Your usual from {r.name} (₹{total}) is over your ₹{budget} budget"
    return {"restaurant_id": r.id, "restaurant_name": r.name, "items": items, "subtotal": sub, "delivery_fee": fee,
            "total": total, "skipped": skipped}, None


def recommend(db: Session, user: User, budget: int | None = None) -> dict:
    budget = budget if budget is not None else user.default_budget
    orders = _history(db, user)
    out = {"has_history": bool(orders), "prompt": PROMPT, "usual": None, "unavailable_reason": None,
           "frequent_dishes": [], "frequent_restaurants": []}
    if not orders:
        return out
    r_count = Counter(o.restaurant_id for o in orders)          # number of (non-cancelled) orders per restaurant
    last_at = {}
    for o in orders:                                             # orders are newest-first
        last_at.setdefault(o.restaurant_id, o.created_at)
    d_count: Counter = Counter()
    d_info: dict[str, tuple[str, str]] = {}
    for o in orders:
        for oi in {i.dish_id: i for i in o.items}.values():     # count once per order
            d_count[oi.dish_id] += 1
            d_info.setdefault(oi.dish_id, (oi.name, o.restaurant_id))
    names = {r.id: r.name for r in db.scalars(select(Restaurant).where(Restaurant.id.in_(list(r_count))))}
    out["frequent_restaurants"] = [{"restaurant_id": rid, "name": names[rid], "orders": r_count[rid]}
                                   for rid in sorted(r_count, key=lambda x: (-r_count[x], -last_at[x].timestamp()))][:5]
    out["frequent_dishes"] = [{"dish_id": did, "name": d_info[did][0], "restaurant_name": names.get(d_info[did][1]),
                               "times": n} for did, n in sorted(d_count.items(), key=lambda kv: -kv[1]) if n >= 2][:5]
    reasons = []
    for rid in sorted(r_count, key=lambda x: (-r_count[x], -last_at[x].timestamp())):
        last_order = next(o for o in orders if o.restaurant_id == rid)   # most recent order there
        basket, why = _basket(db, user, last_order, budget)
        if basket:
            basket["times_ordered"] = r_count[rid]
            basket["basis"] = "frequent" if r_count[rid] >= 2 else "last_order"
            basket["source_order_id"] = last_order.id
            out["usual"] = basket
            break
        reasons.append(why)
    if not out["usual"]:
        out["unavailable_reason"] = reasons[0] if reasons else None
    return out


def compact_for_agent(db: Session, user: User) -> str:
    rec = recommend(db, user)
    u = rec["usual"]
    if not u:
        return ""
    items = ", ".join(f"{i['quantity']}x {i['name']} ({i['dish_id']})" for i in u["items"])
    skipped = f" Skipped (unsafe/unavailable): {', '.join(s['name'] for s in u['skipped'])}." if u["skipped"] else ""
    return (f"User's usual order (from real order history, orderable right now): {u['restaurant_name']} ({u['restaurant_id']}): "
            f"{items} = ₹{u['total']} incl. delivery.{skipped}")
