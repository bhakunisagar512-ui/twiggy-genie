import math
import secrets
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from ..core.config import get_settings
from ..core.errors import DomainError
from ..models import Cart, Confirmation, Order, OrderItem, User, utcnow
from . import cart as cart_svc
from . import notifications, preferences
from .catalog import default_address

# Orders placed before the cancellation window existed (cancellation_deadline IS NULL) keep this legacy timer flow.
FLOW = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
# New lifecycle: PLACED --(deadline passes)--> AWAITING_ACCEPTANCE --(explicit restaurant event)--> ACCEPTED -> PREPARING -> ...
# (the brief's PLACED->ACCEPTED->PREPARING->OUT_FOR_DELIVERY->DELIVERED, with an extra waiting state between PLACED and ACCEPTED)
POST_ACCEPT = ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
ACTIVE = ["PLACED", "ACCEPTED", "AWAITING_ACCEPTANCE", "PREPARING", "OUT_FOR_DELIVERY"]
UTC = timezone.utc


def _aware(dt: datetime | None) -> datetime | None:
    """Columns may come back naive (SQLite) or aware (Postgres); internally everything is UTC-aware."""
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _iso(dt: datetime | None) -> str | None:
    d = _aware(dt)
    return d.replace(tzinfo=None).isoformat() + "Z" if d else None


def _now() -> datetime:
    return datetime.now(UTC)


def _naive(dt: datetime) -> datetime:
    return _aware(dt).replace(tzinfo=None)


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
                  history=[{"status": "PLACED", "at": now.isoformat() + "Z"}], status_changed_at=now, created_at=now,
                  cancellation_deadline=now.replace(tzinfo=UTC) + timedelta(seconds=get_settings().cancel_window_seconds))
    for it in summary["items"]:
        order.items.append(OrderItem(dish_id=it["dish_id"], name=it["name"], unit_price=it["unit_price"], quantity=it["quantity"]))
    db.add(order)
    notifications.record(db, order, "PLACED", now)
    cart.items.clear()
    cart.restaurant_id = None
    cart.budget_override = None
    cart.version += 1
    db.commit()
    preferences.refresh_safely(db, user)
    return order_view(order)


def order_view(o: Order) -> dict:
    remaining = None
    if o.status not in ("DELIVERED", "CANCELLED"):
        elapsed = (utcnow() - o.created_at).total_seconds() / 60
        remaining = max(0, round(o.eta_minutes - elapsed))
    now, dl = _now(), _aware(o.cancellation_deadline)
    cancellable = o.status == "PLACED" and dl is not None and now < dl
    return {"order_id": o.id, "status": o.status, "restaurant_id": o.restaurant_id,
            "restaurant_name": o.restaurant.name if o.restaurant else None,
            "items": [{"name": i.name, "quantity": i.quantity, "unit_price": i.unit_price} for i in o.items],
            "subtotal": o.subtotal, "delivery_fee": o.delivery_fee, "total": o.total, "eta_min": o.eta_minutes,
            "eta_remaining_min": remaining, "placed_at": o.created_at.isoformat() + "Z", "history": o.history,
            "cancellation_deadline": _iso(dl), "cancellable": cancellable,
            "cancel_seconds_remaining": math.ceil((dl - now).total_seconds()) if cancellable else 0,
            "accepted_at": _iso(o.accepted_at), "server_time": _iso(now)}


def _record(db: Session, o: Order, status: str, at: datetime, **extra) -> None:
    """After a successful conditional UPDATE: sync the row, append history, notify. Caller commits (same txn)."""
    db.refresh(o)
    o.history = [*o.history, {"status": status, "at": _iso(at), **extra}]
    notifications.record(db, o, status, _naive(at))


def expire(db: Session, o: Order, now: datetime | None = None) -> bool:
    """PLACED -> AWAITING_ACCEPTANCE once the deadline has passed. Conditional + idempotent. NEVER starts preparation."""
    dl = _aware(o.cancellation_deadline)
    now = now or _now()
    if o.status != "PLACED" or dl is None or now < dl:
        return False
    res = db.execute(update(Order).where(Order.id == o.id, Order.status == "PLACED", Order.cancellation_deadline <= now)
                     .values(status="AWAITING_ACCEPTANCE", status_changed_at=_naive(dl)).execution_options(synchronize_session=False))
    if res.rowcount != 1:  # someone else (cancel / another reconcile) already moved it
        db.refresh(o)
        return False
    _record(db, o, "AWAITING_ACCEPTANCE", dl)
    return True


def advance(db: Session, order: Order, now=None) -> bool:
    """Reconcile an order's time-driven state. Idempotent. Restaurant acceptance is NOT time-driven."""
    now = now or utcnow()
    step = get_settings().sim_step_seconds
    changed = expire(db, order, now.replace(tzinfo=UTC))
    legacy = order.cancellation_deadline is None
    flow = FLOW if legacy else POST_ACCEPT
    while order.status in flow[:-1] and (now - order.status_changed_at).total_seconds() >= step:
        nxt = flow[flow.index(order.status) + 1]
        order.status = nxt
        order.status_changed_at = order.status_changed_at + timedelta(seconds=step)
        order.history = [*order.history, {"status": nxt, "at": order.status_changed_at.isoformat() + "Z"}]
        notifications.record(db, order, nxt, order.status_changed_at)
        changed = True
    return changed


def advance_all(db: Session) -> int:
    n = 0
    for o in db.scalars(select(Order).where(Order.status.in_(ACTIVE))):
        n += advance(db, o)
    db.commit()
    return n


def accept(db: Session, order_id: str, source: str = "restaurant") -> dict:
    """Explicit restaurant acceptance event: AWAITING_ACCEPTANCE -> ACCEPTED. Idempotent; never for cancelled orders."""
    o = db.get(Order, order_id)
    if not o:
        raise DomainError("ORDER_NOT_FOUND", f"No order {order_id}", 404)
    expire(db, o)
    if o.status in POST_ACCEPT:  # duplicate event: no-op, no second notification
        db.commit()
        return order_view(o)
    if o.status != "AWAITING_ACCEPTANCE":
        st = o.status
        db.commit()
        if st == "CANCELLED":
            raise DomainError("ORDER_CANCELLED", "Order was cancelled; it cannot be accepted", 409)
        raise DomainError("NOT_AWAITING_ACCEPTANCE", f"Order is {st}; only AWAITING_ACCEPTANCE orders can be accepted", 409)
    now = _now()
    res = db.execute(update(Order).where(Order.id == o.id, Order.status == "AWAITING_ACCEPTANCE")
                     .values(status="ACCEPTED", accepted_at=now, status_changed_at=_naive(now)).execution_options(synchronize_session=False))
    if res.rowcount != 1:
        db.refresh(o)
        st = o.status
        db.commit()
        if st in POST_ACCEPT:
            return order_view(o)
        raise DomainError("ORDER_CANCELLED" if st == "CANCELLED" else "NOT_AWAITING_ACCEPTANCE", f"Order is {st}", 409)
    _record(db, o, "ACCEPTED", now, source=source)
    db.commit()
    return order_view(o)


def simulate_restaurant_acceptance(db: Session) -> int:
    """Simulator-only: the simulated restaurant answers sim_accept_seconds after the order starts awaiting acceptance.
    This is an explicit acceptance event, not a side effect of the countdown. Disabled when sim_accept_seconds < 0."""
    delay = get_settings().sim_accept_seconds
    if delay < 0:
        return 0
    cutoff = utcnow() - timedelta(seconds=delay)
    ids = db.scalars(select(Order.id).where(Order.status == "AWAITING_ACCEPTANCE", Order.status_changed_at <= cutoff)).all()
    n = 0
    for oid in ids:
        try:
            accept(db, oid, source="simulator")
            n += 1
        except DomainError:
            db.rollback()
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
    if o.status == "CANCELLED":  # idempotent
        return order_view(o)
    now = _now()
    expire(db, o, now)
    if o.status == "PLACED" and o.cancellation_deadline is not None:
        # atomic: succeeds only while still PLACED *and* strictly before the deadline
        res = db.execute(update(Order).where(Order.id == o.id, Order.user_id == user.id, Order.status == "PLACED",
                                             Order.cancellation_deadline > now)
                         .values(status="CANCELLED", status_changed_at=_naive(now)).execution_options(synchronize_session=False))
        if res.rowcount == 1:
            _record(db, o, "CANCELLED", now)
            db.commit()
            preferences.refresh_safely(db, user)
            return order_view(o)
        db.refresh(o)
    st, legacy = o.status, o.cancellation_deadline is None
    view = order_view(o) if st == "CANCELLED" else None
    db.commit()  # persist any reconciliation done above before refusing
    if view:
        return view
    if legacy:
        raise DomainError("CANNOT_CANCEL", f"Order is {st}; this order has no cancellation window", 409)
    if st in ("AWAITING_ACCEPTANCE", "PLACED"):
        raise DomainError("CANCELLATION_WINDOW_EXPIRED",
                          "The 3-minute cancellation window has ended; the order is waiting for the restaurant", 409)
    if st in ("ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY"):
        raise DomainError("ORDER_ALREADY_ACCEPTED", f"The restaurant already accepted this order ({st}); it can no longer be cancelled", 409)
    raise DomainError("CANNOT_CANCEL", f"Order is {st} and cannot be cancelled", 409)


def list_orders(db: Session, user: User, limit: int = 20) -> list[dict]:
    rows = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc()).limit(limit)).all()
    for o in rows:
        advance(db, o)
    db.commit()
    return [order_view(o) for o in rows]
