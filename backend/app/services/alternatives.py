"""Smart alternatives for a dish that is unavailable (restaurant closed), unsafe for the profile, or over budget.

Pure SQL/Python scoring (no LLM). Every returned dish is: currently available (restaurant open), safe for the
user's diet + allergens, and affordable under the budget when one applies. Each carries a short reason."""
import re
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import Dish, Restaurant, User
from . import guardrails
from .cart import delivery_fee
from .catalog import default_address, distance_km
from .eta import eta_minutes

_STOP = {"with", "and", "the", "of", "in", "a", "style", "special", "large", "small", "regular", "medium", "combo"}


def _tokens(name: str) -> set[str]:
    return {t for t in re.findall(r"[a-z]+", name.lower()) if t not in _STOP and len(t) > 2}


def _reason(src: Dish, src_r: Restaurant, d: Dish, r: Restaurant, overlap: float, saved: int) -> str:
    bits = []
    if overlap >= 0.5:
        bits.append("very similar dish")
    elif overlap > 0:
        bits.append("similar dish")
    if r.cuisine == src_r.cuisine:
        bits.append(f"same {r.cuisine} cuisine")
    if src.veg_type == d.veg_type:
        bits.append({"veg": "vegetarian", "egg": "egg-based", "nonveg": "non-veg"}.get(d.veg_type, d.veg_type) + " like your pick")
    if r.id == src_r.id:
        bits.append("same restaurant")
    if saved > 0:
        bits.append(f"₹{saved} cheaper")
    bits.append(f"rated {d.rating:g}")
    return ", ".join(bits)


def alternatives_for(db: Session, user: User, dish: Dish, quantity: int = 1, budget_total: int | None = None,
                     base_subtotal: int = 0, same_restaurant_only: bool = False, limit: int = 3) -> list[dict]:
    """budget_total: max total (incl. delivery) for the whole cart; base_subtotal: other items already in the cart."""
    src_r = db.get(Restaurant, dish.restaurant_id)
    addr = default_address(db, user)
    stmt = select(Dish, Restaurant).join(Restaurant, Dish.restaurant_id == Restaurant.id).where(
        Restaurant.is_open.is_(True), Restaurant.city == addr.city, Dish.id != dish.id)
    if same_restaurant_only:
        stmt = stmt.where(Restaurant.id == dish.restaurant_id)
    src_tokens = _tokens(dish.name)
    scored = []
    for d, r in db.execute(stmt):
        if not guardrails.check_dish(user.diet, user.allergens, d).ok:
            continue
        sub = base_subtotal + d.price * quantity
        if budget_total is not None and sub + delivery_fee(sub) > budget_total:
            continue
        toks = _tokens(d.name)
        overlap = len(src_tokens & toks) / len(src_tokens | toks) if (src_tokens | toks) else 0.0
        score = (4 * overlap + (3 if r.cuisine == src_r.cuisine else 0) + (1 if d.veg_type == dish.veg_type else 0)
                 + (1.5 if r.id == src_r.id else 0) + max(0.0, 2 - abs(d.price - dish.price) / max(dish.price, 1) * 2)
                 + d.rating / 5)
        scored.append((score, d, r, overlap))
    scored.sort(key=lambda t: (-t[0], -t[1].rating, t[1].price, t[1].id))
    out, seen_names = [], set()
    for score, d, r, overlap in scored:
        key = (r.id, d.name.lower())          # the dataset repeats dish names inside a restaurant
        if key in seen_names:
            continue
        seen_names.add(key)
        out.append({"dish_id": d.id, "name": d.name, "price": d.price, "rating": d.rating, "veg_type": d.veg_type,
                    "restaurant_id": r.id, "restaurant_name": r.name, "cuisine": r.cuisine,
                    "eta_min": eta_minutes(d.prep_minutes, distance_km(addr, r)),
                    "reason": _reason(dish, src_r, d, r, overlap, dish.price - d.price)})
        if len(out) == limit:
            break
    return out


def explain(db: Session, user: User, dish: Dish, quantity: int = 1, budget: int | None = None) -> dict:
    """Why the dish can't be ordered as-is, plus alternatives that can."""
    r = dish.restaurant
    v = guardrails.check_dish(user.diet, user.allergens, dish)
    sub = dish.price * quantity
    problems = []
    if not r.is_open:
        problems.append("restaurant_closed")
    if not v.ok:
        problems.append("not_safe_for_profile")
    if budget is not None and sub + delivery_fee(sub) > budget:
        problems.append("over_budget")
    return {"dish_id": dish.id, "dish_name": dish.name, "available": bool(r.is_open), "problems": problems,
            "alternatives": alternatives_for(db, user, dish, quantity, budget)}


def hint(alts: list[dict]) -> str:
    """Compact text appended to error messages that the agent (or user) reads."""
    if not alts:
        return ""
    return " Alternatives you can order now: " + "; ".join(
        f"{a['name']} ({a['dish_id']}) at {a['restaurant_name']} ₹{a['price']} — {a['reason']}" for a in alts) + "."
