"""Order notifications. Rows are created ONLY where an order's status really changes
(orders.place / orders.advance / orders.cancel); nothing is ever fabricated or back-filled."""
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from ..models import Notification, Order, User, utcnow

PHRASES = {
    "PLACED": "was placed", "AWAITING_ACCEPTANCE": "is waiting for restaurant confirmation", "ACCEPTED": "was accepted by the restaurant", "PREPARING": "is being prepared",
    "OUT_FOR_DELIVERY": "is out for delivery", "DELIVERED": "was delivered", "CANCELLED": "was cancelled",
}


def message_for(order_id: str, status: str) -> str:
    return f"Order #{order_id} {PHRASES.get(status, status.lower().replace('_', ' '))}"


def record(db: Session, order: Order, status: str, at=None) -> None:
    """Add the notification for (order, status) unless it already exists. Caller commits."""
    exists = db.scalar(select(Notification.id).where(Notification.order_id == order.id, Notification.status == status))
    if exists is None:
        db.add(Notification(user_id=order.user_id, order_id=order.id, status=status,
                            message=message_for(order.id, status), created_at=at or utcnow()))


def _view(n: Notification) -> dict:
    return {"id": n.id, "order_id": n.order_id, "status": n.status, "message": n.message,
            "created_at": n.created_at.isoformat() + "Z", "read": n.read_at is not None}


def unread_count(db: Session, user: User) -> int:
    return db.scalar(select(func.count()).select_from(Notification)
                     .where(Notification.user_id == user.id, Notification.read_at.is_(None))) or 0


def list_for(db: Session, user: User, limit: int = 30) -> dict:
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id)
                      .order_by(Notification.id.desc()).limit(limit)).all()
    items = [_view(n) for n in rows]
    return {"unread_count": unread_count(db, user), "latest": items[0] if items else None, "items": items}


def mark_read(db: Session, user: User, ids: list[int] | None = None, order_id: str | None = None) -> int:
    """Mark the user's own notifications read (all, or by id list / order). Returns the new unread count."""
    stmt = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if ids is not None:
        stmt = stmt.where(Notification.id.in_(ids))
    if order_id is not None:
        stmt = stmt.where(Notification.order_id == order_id)
    db.execute(stmt.values(read_at=utcnow()))
    db.commit()
    return unread_count(db, user)
