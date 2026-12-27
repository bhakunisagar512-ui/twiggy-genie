"""Persistent preference memory (deterministic, no LLM, no embeddings).

LEARNED (from the user's REAL non-cancelled orders placed after the last reset): frequent restaurants / dishes /
cuisines with recency-decayed scores, typical spend, veg leaning. The snapshot is recomputed from scratch every time,
so it is idempotent (re-running or duplicate order events can never inflate counts). One order is only "emerging";
2-3 orders "established"; 4+ "strong" - only established+ preferences are used for suggestions.
EXPLICIT (told by the user): likes / dislikes. Profile diet, allergens and budget ALWAYS win: suggestions go through
guardrails.check_dish, restaurant open-ness and the budget; dislikes only ever REMOVE things, likes only rank."""
import re
from collections import defaultdict
from statistics import median
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..core.errors import DomainError
from ..models import Dish, Order, Restaurant, User, UserPreference, utcnow
from . import guardrails
from .cart import delivery_fee

HALF_LIFE_DAYS = 30.0
MAX_ITEMS = 20
MAX_LEN = 40
NOTE = ("Your diet, allergens and budget settings always take priority over remembered preferences; "
        "remembered preferences only rank and suggest, they never override your current request.")


def _row(db: Session, user: User, create: bool = False) -> UserPreference | None:
    row = db.get(UserPreference, user.id)
    if row is None and create:
        row = UserPreference(user_id=user.id, learned={}, explicit={"likes": [], "dislikes": []}, updated_at=utcnow())
        db.add(row)
        db.flush()
    return row


def _strength(n: int) -> str:
    return "strong" if n >= 4 else "established" if n >= 2 else "emerging"


def _decay(order: Order, now) -> float:
    age_days = max(0.0, (now - order.created_at).total_seconds() / 86400)
    return 0.5 ** (age_days / HALF_LIFE_DAYS)


def compute_learned(db: Session, user: User, since=None) -> dict:
    stmt = select(Order).where(Order.user_id == user.id, Order.status != "CANCELLED")
    if since is not None:
        stmt = stmt.where(Order.created_at > since)
    orders = list(db.scalars(stmt.order_by(Order.created_at.desc()).limit(100)))
    now = utcnow()
    rests = {r.id: r for r in db.scalars(select(Restaurant).where(Restaurant.id.in_({o.restaurant_id for o in orders})))} if orders else {}
    r_n, r_s = defaultdict(int), defaultdict(float)
    c_n, c_s = defaultdict(int), defaultdict(float)
    d_n, d_s, d_info = defaultdict(int), defaultdict(float), {}
    prices, veg_units, units = [], 0, 0
    dish_veg = {d.id: d.veg_type for d in db.scalars(select(Dish).where(Dish.id.in_({i.dish_id for o in orders for i in o.items})))} if orders else {}
    for o in orders:
        w = _decay(o, now)
        r_n[o.restaurant_id] += 1
        r_s[o.restaurant_id] += w
        cu = rests[o.restaurant_id].cuisine
        c_n[cu] += 1
        c_s[cu] += w
        for i in {i.dish_id: i for i in o.items}.values():       # once per order
            d_n[i.dish_id] += 1
            d_s[i.dish_id] += w
            d_info.setdefault(i.dish_id, (i.name, o.restaurant_id))
        for i in o.items:
            prices.append(i.unit_price)
            units += i.quantity
            veg_units += i.quantity if dish_veg.get(i.dish_id) == "veg" else 0
    top = lambda n, s: sorted(n, key=lambda k: (-s[k], k))
    out = {
        "orders_considered": len(orders),
        "restaurants": [{"restaurant_id": k, "name": rests[k].name, "orders": r_n[k], "strength": _strength(r_n[k])}
                        for k in top(r_n, r_s)[:5]],
        "cuisines": [{"cuisine": k, "orders": c_n[k], "strength": _strength(c_n[k])} for k in top(c_n, c_s)[:5]],
        "dishes": [{"dish_id": k, "name": d_info[k][0], "restaurant_name": rests[d_info[k][1]].name,
                    "times": d_n[k], "strength": _strength(d_n[k])} for k in top(d_n, d_s)[:6]],
        "typical_order_total": None, "typical_dish_price": None, "veg_share": None,
    }
    if orders:
        totals = [o.total for o in orders[:20]]
        out["typical_order_total"] = {"min": min(totals), "median": int(median(totals)), "max": max(totals)}
        out["typical_dish_price"] = int(median(prices))
        out["veg_share"] = round(veg_units / units, 2) if units else None
    return out


def refresh(db: Session, user: User) -> UserPreference:
    """Recompute + persist the learned snapshot (idempotent). Caller commits."""
    row = _row(db, user, create=True)
    row.learned = compute_learned(db, user, row.reset_at)
    row.updated_at = utcnow()
    return row


def refresh_safely(db: Session, user: User) -> None:
    """Called after order events. Preference memory must never break placing/cancelling an order."""
    try:
        refresh(db, user)
        db.commit()
    except Exception:
        db.rollback()


def _clean(items, label: str) -> list[str]:
    if not isinstance(items, list):
        raise DomainError("INVALID_PREFERENCES", f"{label} must be a list", 422)
    out: list[str] = []
    for x in items:
        t = re.sub(r"\s+", " ", str(x)).strip().lower()
        if not t:
            continue
        if len(t) > MAX_LEN or re.search(r"[<>{}\[\]\\`]", t):
            raise DomainError("INVALID_PREFERENCES", f"Invalid entry in {label}", 422)
        if t not in out:
            out.append(t)
    if len(out) > MAX_ITEMS:
        raise DomainError("INVALID_PREFERENCES", f"At most {MAX_ITEMS} {label}", 422)
    return out


def set_explicit(db: Session, user: User, likes: list[str] | None, dislikes: list[str] | None) -> dict:
    row = _row(db, user, create=True)
    cur = row.explicit or {"likes": [], "dislikes": []}
    lk = _clean(likes, "likes") if likes is not None else list(cur.get("likes", []))
    dl = _clean(dislikes, "dislikes") if dislikes is not None else list(cur.get("dislikes", []))
    if likes is not None and dislikes is None:      # newest instruction wins on conflict
        dl = [x for x in dl if x not in lk]
    elif dislikes is not None and likes is None:
        lk = [x for x in lk if x not in dl]
    else:
        dl = [x for x in dl if x not in lk]
    row.explicit = {"likes": lk, "dislikes": dl}
    row.updated_at = utcnow()
    db.commit()
    return view(db, user)


def reset(db: Session, user: User) -> dict:
    """Forget everything: explicit lists cleared and learning restarts from now (orders themselves are untouched)."""
    row = _row(db, user, create=True)
    row.explicit = {"likes": [], "dislikes": []}
    row.learned = {}
    row.reset_at = utcnow()
    row.updated_at = utcnow()
    db.commit()
    return view(db, user)


def dislikes(db: Session, user: User) -> list[str]:
    row = _row(db, user)
    return list((row.explicit or {}).get("dislikes", [])) if row else []


def is_disliked(name: str, dl: list[str]) -> bool:
    n = name.lower()
    return any(d in n for d in dl)


def suggest(db: Session, user: User, budget: int | None = None, limit: int = 3) -> list[dict]:
    """Orderable-now suggestions explained by memory. Safety/availability/budget filters are applied FIRST."""
    from .catalog import default_address
    row = _row(db, user)
    if row is None or not row.learned and not (row.explicit or {}).get("likes"):
        return []
    L, E = row.learned or {}, row.explicit or {}
    dl, likes = E.get("dislikes", []), E.get("likes", [])
    budget = budget if budget is not None else user.default_budget
    try:
        city = default_address(db, user).city
    except DomainError:
        city = user.city
    fav_cuisines = [c["cuisine"] for c in L.get("cuisines", []) if c["strength"] != "emerging"][:2]
    fav_rests = {r["restaurant_id"]: r["orders"] for r in L.get("restaurants", []) if r["strength"] != "emerging"}
    rests = list(db.scalars(select(Restaurant).where(Restaurant.city.ilike(city), Restaurant.is_open.is_(True))))
    cand = [r for r in rests if r.id in fav_rests or r.cuisine in fav_cuisines or likes]
    dishes: dict[str, list[Dish]] = defaultdict(list)
    if cand:
        for d in db.scalars(select(Dish).where(Dish.restaurant_id.in_([r.id for r in cand]))):
            dishes[d.restaurant_id].append(d)
    out = []
    for r in cand:
        ok = [d for d in dishes[r.id] if guardrails.check_dish(user.diet, user.allergens, d).ok
              and not is_disliked(d.name, dl) and (budget is None or d.price + delivery_fee(d.price) <= budget)]
        if not ok:
            continue
        liked = [d for d in ok if any(k in d.name.lower() for k in likes)]
        if liked:
            d, why, rank = max(liked, key=lambda d: d.rating), f"You told Genie you like {next(k for k in likes if k in max(liked, key=lambda d: d.rating).name.lower())}", 0
        elif r.id in fav_rests or r.cuisine in fav_cuisines:
            d = max(ok, key=lambda d: (d.rating, -d.price))
            why = (f"You've ordered from {r.name} {fav_rests[r.id]} times" if r.id in fav_rests
                   else f"You often order {r.cuisine}")
            rank = 1 if r.id in fav_rests else 2
        else:
            continue
        out.append((rank, -d.rating, {"restaurant_id": r.id, "restaurant_name": r.name, "dish_id": d.id,
                                      "dish_name": d.name, "price": d.price, "reason": why}))
    out.sort(key=lambda t: (t[0], t[1]))
    return [o[2] for o in out[:limit]]


def view(db: Session, user: User) -> dict:
    row = refresh(db, user)
    db.commit()
    return {"learned": row.learned, "explicit": row.explicit, "reset_at": row.reset_at.isoformat() + "Z" if row.reset_at else None,
            "profile": {"diet": user.diet, "allergens": user.allergens, "default_budget": user.default_budget},
            "note": NOTE, "suggestions": suggest(db, user)}


def compact_for_agent(db: Session, user: User) -> str:
    row = _row(db, user)
    if row is None:
        return ""
    L, E = row.learned or {}, row.explicit or {}
    parts = []
    cu = [f"{c['cuisine']} ({c['orders']}x)" for c in L.get("cuisines", []) if c["strength"] != "emerging"][:3]
    rs = [f"{r['name']} ({r['orders']}x)" for r in L.get("restaurants", []) if r["strength"] != "emerging"][:3]
    ds = [f"{d['name']} ({d['times']}x)" for d in L.get("dishes", []) if d["strength"] != "emerging"][:3]
    if cu: parts.append("favourite cuisines: " + ", ".join(cu))
    if rs: parts.append("frequent restaurants: " + ", ".join(rs))
    if ds: parts.append("often orders: " + ", ".join(ds))
    t = L.get("typical_order_total")
    if t and L.get("orders_considered", 0) >= 2:
        parts.append(f"typical order ₹{t['min']}-₹{t['max']}")
    if E.get("likes"): parts.append("likes: " + ", ".join(E["likes"]))
    if E.get("dislikes"): parts.append("DISLIKES (never add these): " + ", ".join(E["dislikes"]))
    if not parts:
        return ""
    sug = "; ".join(f"{s['dish_name']} at {s['restaurant_name']} ({s['dish_id']}, ₹{s['price']}) - {s['reason']}" for s in suggest(db, user, limit=2))
    return ("Remembered preferences (soft hints from real order history/explicit input; the user's current request, diet, "
            "allergens and budget ALWAYS win; mention them only when useful, briefly saying why): " + "; ".join(parts) + "."
            + (f" Orderable-now ideas if the user is undecided: {sug}." if sug else ""))
