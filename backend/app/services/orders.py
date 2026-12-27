import secrets
from datetime import timedelta
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from ..core.config import get_settings
from ..core.errors import DomainError
from ..models import Cart, Confirmation, Order, OrderItem, User, utcnow
from . import cart as cart_svc
from . import notifications
from .catalog import default_address

FLOW = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CANCELLABLE = {"PLACED", "ACCEPTED"}


def preview(db: Session, user: User) -> dict:
    s = get_settings()
    cart = cart_svc.get_cart(db, user)
    summary = cart_svc.validate_cart(db, user, cart)  # raises on closed/diet/allergen/budget
    h = cart_svc.cart_hash(user.id, summary)
    db.execute(update(Confirmation).where(Confirmation.user_id == user.id, Confirmation.used_at.is_(None),
                                          Confirmation.superseded_at.is_(None)).values(superseded_at=utcnow()))
    conf = Confirmation(id="cf_" + secrets.token_urlsafe(24), user_id=user.id, cart_hash=h, total=summary["total"],
                        requires_high_value_ack=summary["total"] > s.high_value_threshold, snapshot=summary,
                        expires_at=utcnow() + timedelta(seconds=s.confirmation_ttl_seconds))
    db.add(conf)
    db.commit()
    addr = default_address(db, user)
    return {**summary, "confirmation_id": conf.id, "expires_at": conf.expires_at.isoformat() + "Z",
            "expires_in_s": s.confirmation_ttl_seconds, "requires_high_value_ack": conf.requires_high_value_ack,
            "deliver_to": f"{addr.line1}, {addr.city}",
            "notice": "Show this preview to the user and wait for their explicit yes before place_order."
                      + (f" Total exceeds ₹{s.high_value_threshold}: ask for a second, separate confirmation, then call place_order with acknowledge_high_value=true." if conf.requires_high_value_ack else "")}


def place(db: Session, user: User, confirmation_id: str, acknowledge_high_value: bool = False) -> dict:
    now = utcnow()
    conf = db.get(Confirmation, confirmation_id)
    # same error for "missing" and "someone else's" -> no existence oracle
    if not conf or conf.user_id != user.id:
        raise DomainError("INVALID_CONFIRMATION", "Unknown confirmation_id. Call preview_order first.", 403)
    if conf.used_at is not None:
        raise DomainError("CONFIRMATION_USED", "This confirmation was already used", 409)
    if conf.superseded_at is not None:
        raise DomainError("CART_CHANGED", "Cart changed after preview; call preview_order again", 409)
    if conf.expires_at <= now:
        raise DomainError("CONFIRMATION_EXPIRED", "Confirmation expired; call preview_order again", 410)
    if conf.requires_high_value_ack and not acknowledge_high_value:
        raise DomainError("HIGH_VALUE_ACK_REQUIRED",
                          f"Order total ₹{conf.total} exceeds ₹{get_settings().high_value_threshold}; get a second explicit confirmation from the user", 409)
    cart = cart_svc.get_cart(db, user)
    summary = cart_svc.validate_cart(db, user, cart)  # re-check open/diet/allergen/budget at placement time
    if cart_svc.cart_hash(user.id, summary) != conf.cart_hash or summary["total"] != conf.total:
        raise DomainError("CART_CHANGED", "Cart or price changed since preview; call preview_order again", 409)
    # Atomic single-use consume: only one concurrent caller can flip used_at from NULL.
    res = db.execute(update(Confirmation).where(
        Confirmation.id == conf.id, Confirmation.user_id == user.id, Confirmation.used_at.is_(None),
        Confirmation.superseded_at.is_(None), Confirmation.expires_at > now).values(used_at=now))
    if res.rowcount != 1:
        db.rollback()
        raise DomainError("CONFIRMATION_USED", "This confirmation was already used", 409)
    addr = default_address(db, user)
    order = Order(id="TW" + secrets.token_hex(4).upper(), user_id=user.id, restaurant_id=cart.restaurant_id,
                  confirmation_id=conf.id, subtotal=summary["subtotal"], delivery_fee=summary["delivery_fee"],
                  total=summary["total"], eta_minutes=summary["eta_min"],
                  address_snapshot={"line1": addr.line1, "city": addr.city, "lat": addr.lat, "lng": addr.lng},
                  history=[{"status": "PLACED", "at": now.isoformat() + "Z"}], status_changed_at=now)
    for it in summary["items"]:
        order.items.append(OrderItem(dish_id=it["dish_id"], name=it["name"], unit_price=it["unit_price"], quantity=it["quantity"]))
    db.add(order)
    notifications.record(db, order, "PLACED", now)
    cart.items.clear()
    cart.restaurant_id = None
    cart.budget_override = None
    cart.version += 1
    db.commit()
    return order_view(order)


def order_view(o: Order) -> dict:
    remaining = None
    if o.status not in ("DELIVERED", "CANCELLED"):
        elapsed = (utcnow() - o.created_at).total_seconds() / 60
        remaining = max(0, round(o.eta_minutes - elapsed))
    return {"order_id": o.id, "status": o.status, "restaurant_id": o.restaurant_id,
            "restaurant_name": o.restaurant.name if o.restaurant else None,
            "items": [{"name": i.name, "quantity": i.quantity, "unit_price": i.unit_price} for i in o.items],
            "subtotal": o.subtotal, "delivery_fee": o.delivery_fee, "total": o.total, "eta_min": o.eta_minutes,
            "eta_remaining_min": remaining, "placed_at": o.created_at.isoformat() + "Z", "history": o.history}


def advance(db: Session, order: Order, now=None) -> bool:
    """Move an order forward by at most the stages whose time has elapsed. Idempotent."""
    now = now or utcnow()
    step = get_settings().sim_step_seconds
    changed = False
    while order.status in FLOW[:-1] and (now - order.status_changed_at).total_seconds() >= step:
        nxt = FLOW[FLOW.index(order.status) + 1]
        order.status = nxt
        order.status_changed_at = order.status_changed_at + timedelta(seconds=step)
        order.history = [*order.history, {"status": nxt, "at": order.status_changed_at.isoformat() + "Z"}]
        notifications.record(db, order, nxt, order.status_changed_at)
        changed = True
    return changed


def advance_all(db: Session) -> int:
    n = 0
    for o in db.scalars(select(Order).where(Order.status.in_(FLOW[:-1]))):
        n += advance(db, o)
    db.commit()
    return n


def _own(db: Session, user: User, order_id: str) -> Order:
    o = db.get(Order, order_id)
    if not o or o.user_id != user.id:
        raise DomainError("ORDER_NOT_FOUND", f"No order {order_id}", 404)
    return o


def track(db: Session, user: User, order_id: str) -> dict:
    o = _own(db, user, order_id)
    if advance(db, o):
        db.commit()
    return order_view(o)


def cancel(db: Session, user: User, order_id: str) -> dict:
    o = _own(db, user, order_id)
    advance(db, o)
    if o.status not in CANCELLABLE:
        raise DomainError("CANNOT_CANCEL", f"Order is {o.status}; only PLACED/ACCEPTED orders can be cancelled", 409)
    o.status = "CANCELLED"
    o.status_changed_at = utcnow()
    o.history = [*o.history, {"status": "CANCELLED", "at": o.status_changed_at.isoformat() + "Z"}]
    notifications.record(db, o, "CANCELLED", o.status_changed_at)
    db.commit()
    return order_view(o)


def list_orders(db: Session, user: User, limit: int = 20) -> list[dict]:
    rows = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc()).limit(limit)).all()
    for o in rows:
        advance(db, o)
    db.commit()
    return [order_view(o) for o in rows]
