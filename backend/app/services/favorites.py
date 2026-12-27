from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..core.errors import DomainError
from ..models import Dish, Favorite, Restaurant, User
from . import guardrails


def _fav(db: Session, user: User, kind: str, item_id: str):
    col = Favorite.restaurant_id if kind == "restaurant" else Favorite.dish_id
    return db.scalar(select(Favorite).where(Favorite.user_id == user.id, col == item_id))


def add(db: Session, user: User, kind: str, item_id: str) -> dict:
    """Idempotent."""
    target = db.get(Restaurant if kind == "restaurant" else Dish, item_id)
    if not target:
        raise DomainError("NOT_FOUND", f"No {kind} {item_id}", 404)
    if not _fav(db, user, kind, item_id):
        db.add(Favorite(user_id=user.id, **{f"{kind}_id": item_id}))
        try:
            db.commit()
        except IntegrityError:  # concurrent duplicate add: already favorited
            db.rollback()
    return {"kind": kind, "id": item_id, "favorite": True}


def remove(db: Session, user: User, kind: str, item_id: str) -> dict:
    """Idempotent; can only ever touch the caller's own rows."""
    f = _fav(db, user, kind, item_id)
    if f:
        db.delete(f)
        db.commit()
    return {"kind": kind, "id": item_id, "favorite": False}


def list_for(db: Session, user: User) -> dict:
    rows = db.scalars(select(Favorite).where(Favorite.user_id == user.id).order_by(Favorite.id.desc())).all()
    rests, dishes = [], []
    for f in rows:
        if f.restaurant_id:
            r = db.get(Restaurant, f.restaurant_id)
            rests.append({"id": r.id, "name": r.name, "cuisine": r.cuisine, "city": r.city, "rating": r.rating,
                          "is_open": r.is_open})
        else:
            d = db.get(Dish, f.dish_id)
            v = guardrails.check_dish(user.diet, user.allergens, d)
            r = d.restaurant
            dishes.append({"id": d.id, "name": d.name, "price": d.price, "restaurant_id": r.id, "restaurant_name": r.name,
                           "is_open": r.is_open, "safe_for_you": v.ok, "unsafe_reason": None if v.ok else v.reason,
                           "available": bool(r.is_open and v.ok)})
    return {"restaurants": rests, "dishes": dishes}


def compact_for_agent(db: Session, user: User, limit: int = 4) -> str:
    """Short text for the agent's per-user context (names + ids only; the agent still uses normal tools)."""
    data = list_for(db, user)
    parts = []
    if data["restaurants"]:
        parts.append("favorite restaurants: " + "; ".join(f"{r['name']} ({r['id']}{'' if r['is_open'] else ', closed'})"
                                                          for r in data["restaurants"][:limit]))
    if data["dishes"]:
        parts.append("favorite dishes: " + "; ".join(f"{d['name']} ({d['id']}, {d['restaurant_name']}, ₹{d['price']}"
                                                     f"{'' if d['available'] else ', unavailable'})" for d in data["dishes"][:limit]))
    return "; ".join(parts)
