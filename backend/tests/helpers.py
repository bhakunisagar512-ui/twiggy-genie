from sqlalchemy import select
from app.core.db import SessionLocal
from app.models import Dish, Restaurant, Order, Confirmation


def q(fn):
    with SessionLocal() as db:
        return fn(db)


def find_dish(city, pred, open_only=True):
    def f(db):
        rs = db.scalars(select(Restaurant).where(Restaurant.city == city, Restaurant.is_open.is_(open_only))).all()
        for r in rs:
            for d in r.dishes:
                if pred(d):
                    return d.id, r.id
    return q(f)


def closed_restaurant():
    return q(lambda db: db.scalars(select(Restaurant).where(Restaurant.is_open.is_(False))).first())


def closed_dish():
    def f(db):
        r = db.scalars(select(Restaurant).where(Restaurant.is_open.is_(False))).first()
        return r.city, db.scalars(select(Dish).where(Dish.restaurant_id == r.id, Dish.veg_type == "veg")).first().id
    return q(f)


def order_count(user_id=None):
    return q(lambda db: len(db.scalars(select(Order)).all()))


def expire_confirmation(cid):
    from datetime import timedelta
    from app.models import utcnow
    with SessionLocal() as db:
        c = db.get(Confirmation, cid)
        c.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()


def expire_window(order_id, seconds_past=1):
    """Move the persisted cancellation deadline into the past (status is deliberately NOT touched)."""
    from datetime import datetime, timedelta, timezone
    with SessionLocal() as db:
        o = db.get(Order, order_id)
        o.cancellation_deadline = datetime.now(timezone.utc) - timedelta(seconds=seconds_past)
        db.commit()
