import hashlib
import json
from datetime import timedelta
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from ..core.config import get_settings
from ..core.errors import DomainError
from ..models import Cart, CartItem, Confirmation, Dish, Restaurant, User, utcnow
from . import guardrails
from .catalog import default_address, distance_km
from .eta import eta_minutes


def get_cart(db: Session, user: User) -> Cart:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if not cart:
        cart = Cart(user_id=user.id)
        db.add(cart)
        db.flush()
    return cart


def delivery_fee(subtotal: int) -> int:
    s = get_settings()
    if subtotal <= 0 or subtotal >= s.free_delivery_above:
        return 0
    return s.delivery_fee


def effective_budget(user: User, cart: Cart) -> int | None:
    return cart.budget_override if cart.budget_override is not None else user.default_budget


def summarize(db: Session, user: User, cart: Cart) -> dict:
    items, subtotal, max_prep = [], 0, 0
    for it in cart.items:
        d = it.dish
        line = d.price * it.quantity
        subtotal += line
        max_prep = max(max_prep, d.prep_minutes)
        items.append({"dish_id": d.id, "name": d.name, "unit_price": d.price, "quantity": it.quantity, "line_total": line,
                      "spice": d.spice_level, "veg_type": d.veg_type})
    fee = delivery_fee(subtotal)
    out = {"restaurant_id": cart.restaurant_id, "restaurant_name": None, "items": items, "subtotal": subtotal,
           "delivery_fee": fee, "total": subtotal + fee, "budget": effective_budget(user, cart), "eta_min": None}
    if cart.restaurant_id:
        r = db.get(Restaurant, cart.restaurant_id)
        out["restaurant_name"], out["is_open"] = r.name, r.is_open
        out["eta_min"] = eta_minutes(max_prep, distance_km(default_address(db, user), r))
    return out


def validate_cart(db: Session, user: User, cart: Cart) -> dict:
    """Full revalidation: open restaurant, diet, allergens, budget. Raises DomainError."""
    if not cart.items:
        raise DomainError("CART_EMPTY", "Cart is empty")
    r = db.get(Restaurant, cart.restaurant_id)
    if not r.is_open:
        raise DomainError("RESTAURANT_CLOSED", f"{r.name} is closed and cannot take orders")
    for it in cart.items:
        v = guardrails.check_dish(user.diet, user.allergens, it.dish)
        if not v.ok:
            raise DomainError(v.code, v.reason)
    s = summarize(db, user, cart)
    b = s["budget"]
    if b is not None and s["total"] > b:
        raise DomainError("BUDGET_EXCEEDED", f"Total ₹{s['total']} exceeds budget ₹{b}")
    return s


def cart_hash(user_id: str, s: dict) -> str:
    canon = {"u": user_id, "r": s["restaurant_id"], "items": sorted((i["dish_id"], i["quantity"], i["unit_price"]) for i in s["items"]),
             "fee": s["delivery_fee"], "total": s["total"]}
    return hashlib.sha256(json.dumps(canon, sort_keys=True).encode()).hexdigest()


def _touch(db: Session, user: User, cart: Cart) -> None:
    """Any cart change bumps version and kills outstanding (unused) confirmations."""
    cart.version += 1
    db.execute(update(Confirmation).where(Confirmation.user_id == user.id, Confirmation.used_at.is_(None),
                                          Confirmation.superseded_at.is_(None)).values(superseded_at=utcnow()))


def _alt_hint(db: Session, user: User, dish: Dish, qty: int, budget_total: int | None, base: int = 0, same_r: bool = False) -> str:
    """Never let a hint failure mask the real, safety-relevant error."""
    try:
        from . import alternatives
        return alternatives.hint(alternatives.alternatives_for(db, user, dish, qty, budget_total, base, same_r))
    except Exception:
        return ""


def add_item(db: Session, user: User, dish_id: str, quantity: int = 1, set_quantity: bool = False,
             budget: int | None = None, replace_cart: bool = False) -> dict:
    dish = db.get(Dish, dish_id)
    if not dish:
        raise DomainError("DISH_NOT_FOUND", f"No dish {dish_id}", 404)
    if quantity < 0 or quantity > 50 or (quantity == 0 and not set_quantity):
        raise DomainError("INVALID_QUANTITY", "quantity must be 1-50 (0 only with set_quantity to remove)")
    cart = get_cart(db, user)
    existing = next((i for i in cart.items if i.dish_id == dish_id), None)
    if set_quantity and quantity == 0:  # removal always allowed
        if existing:
            cart.items.remove(existing)
            if not cart.items:
                cart.restaurant_id = None
                cart.budget_override = None
            _touch(db, user, cart)
        db.commit()
        return summarize(db, user, cart)
    v = guardrails.check_dish(user.diet, user.allergens, dish)
    if not v.ok:
        raise DomainError(v.code, v.reason)
    r = db.get(Restaurant, dish.restaurant_id)
    if not r.is_open:
        raise DomainError("RESTAURANT_CLOSED", f"{r.name} is closed and cannot take orders."
                          + _alt_hint(db, user, dish, max(quantity, 1), effective_budget(user, cart) if budget is None else budget))
    if cart.restaurant_id and cart.restaurant_id != dish.restaurant_id:
        if not replace_cart:
            raise DomainError("CART_RESTAURANT_MISMATCH",
                              "Cart holds items from another restaurant; pass replace_cart=true to start a new cart")
        cart.items.clear()
        cart.budget_override = None
        existing = None
        db.flush()
    new_qty = quantity if (set_quantity or not existing) else existing.quantity + quantity
    if new_qty > 50:
        raise DomainError("INVALID_QUANTITY", "max 50 per item")
    # prospective budget check (before mutating)
    eff_budget = budget if budget is not None else effective_budget(user, cart)
    prospective = sum((new_qty if i.dish_id == dish_id else i.quantity) * i.dish.price for i in cart.items)
    if not existing:
        prospective += new_qty * dish.price
    total = prospective + delivery_fee(prospective)
    if eff_budget is not None and total > eff_budget:
        base = sum(i.quantity * i.dish.price for i in cart.items if i.dish_id != dish_id) if cart.restaurant_id == dish.restaurant_id else 0
        raise DomainError("BUDGET_EXCEEDED",
                          f"Cart total would be ₹{total}, over the budget ₹{eff_budget}. Ask the user whether to raise the budget (pass budget=<amount>) or choose cheaper items."
                          + _alt_hint(db, user, dish, new_qty, eff_budget, base, same_r=base > 0))
    if budget is not None:
        cart.budget_override = budget
    cart.restaurant_id = dish.restaurant_id
    if existing:
        existing.quantity = new_qty
    else:
        cart.items.append(CartItem(dish_id=dish_id, quantity=new_qty))
    db.flush()
    _touch(db, user, cart)
    db.commit()
    db.refresh(cart)
    return summarize(db, user, cart)
