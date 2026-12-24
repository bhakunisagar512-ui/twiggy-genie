from sqlalchemy import select
from sqlalchemy.orm import Session
from ..core.errors import DomainError
from ..models import Address, Dish, Restaurant, User
from . import guardrails
from .eta import eta_minutes, haversine_km
from .sanitize import sanitize_text


def default_address(db: Session, user: User) -> Address:
    addr = db.scalar(select(Address).where(Address.user_id == user.id, Address.is_default.is_(True)))
    if not addr:
        raise DomainError("NO_ADDRESS", "No delivery address on file", 400)
    return addr


def distance_km(addr: Address, r: Restaurant) -> float:
    return haversine_km(addr.lat, addr.lng, r.lat, r.lng)


def dish_view(d: Dish, dist: float) -> dict:
    return {"id": d.id, "name": d.name, "price": d.price, "veg_type": d.veg_type, "jain": d.jain_friendly,
            "spice": d.spice_level, "allergens": d.allergens, "eta_min": eta_minutes(d.prep_minutes, dist),
            "rating": d.rating}


def _match(d: Dish, query: str | None) -> bool:
    if not query:
        return True
    name = d.name.lower()
    return all(t in name for t in query.lower().split())


def _dish_ok(d: Dish, f: dict, dist: float) -> bool:
    if f.get("max_price") is not None and d.price > f["max_price"]:
        return False
    if f.get("min_spice") is not None and d.spice_level < f["min_spice"]:
        return False
    if f.get("max_spice") is not None and d.spice_level > f["max_spice"]:
        return False
    if f.get("max_eta") is not None and eta_minutes(d.prep_minutes, dist) > f["max_eta"]:
        return False
    return _match(d, f.get("query"))


def search_restaurants(db: Session, user: User, *, query=None, cuisine=None, city=None, min_rating=None,
                       max_price=None, max_eta=None, min_spice=None, veg_only=False, include_closed=False,
                       limit=8) -> dict:
    addr = default_address(db, user)
    city = city or addr.city
    stmt = select(Restaurant).where(Restaurant.city.ilike(city))
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine}%"))
    if min_rating:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if not include_closed:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    rests = db.scalars(stmt).all()
    ids = [r.id for r in rests]
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id.in_(ids))).all() if ids else []
    by_r: dict[str, list[Dish]] = {}
    for d in dishes:
        by_r.setdefault(d.restaurant_id, []).append(d)
    f = {"query": query, "max_price": max_price, "max_eta": max_eta, "min_spice": min_spice}
    out = []
    for r in rests:
        dist = distance_km(addr, r)
        safe = [d for d in by_r.get(r.id, []) if guardrails.check_dish(user.diet, user.allergens, d).ok
                and (not veg_only or d.veg_type == "veg")]
        matches = [d for d in safe if _dish_ok(d, f, dist)]
        name_hit = bool(query) and all(t in (r.name + " " + r.cuisine).lower() for t in query.lower().split())
        if (query or max_price is not None or max_eta is not None or min_spice is not None) and not matches and not name_hit:
            continue
        if not safe:
            continue
        desc, flagged = sanitize_text(r.description)
        best = sorted(matches or safe, key=lambda d: (-d.rating, d.price))[:3]
        out.append({"id": r.id, "name": r.name, "cuisine": r.cuisine, "rating": r.rating, "price_band": r.price_band,
                    "is_open": r.is_open, "distance_km": round(dist, 1),
                    "eta_min": eta_minutes(min(d.prep_minutes for d in (matches or safe)), dist),
                    "safe_dishes": len(safe), "matching_dishes": len(matches),
                    "top": [{"id": d.id, "name": d.name, "price": d.price, "spice": d.spice_level} for d in best],
                    "description": desc, **({"description_flagged": True} if flagged else {})})
    out.sort(key=lambda x: (-x["matching_dishes"], -x["rating"], x["eta_min"]))
    return {"city": city, "count": len(out), "restaurants": out[:limit]}


def get_menu(db: Session, user: User, restaurant_id: str, *, query=None, max_price=None, min_spice=None,
             max_spice=None, max_eta=None, limit=15) -> dict:
    r = db.get(Restaurant, restaurant_id)
    if not r:
        raise DomainError("RESTAURANT_NOT_FOUND", f"No restaurant {restaurant_id}", 404)
    addr = default_address(db, user)
    dist = distance_km(addr, r)
    all_d = db.scalars(select(Dish).where(Dish.restaurant_id == r.id)).all()
    safe = [d for d in all_d if guardrails.check_dish(user.diet, user.allergens, d).ok]
    f = {"query": query, "max_price": max_price, "min_spice": min_spice, "max_spice": max_spice, "max_eta": max_eta}
    shown = sorted([d for d in safe if _dish_ok(d, f, dist)], key=lambda d: (-d.rating, d.price))
    desc, flagged = sanitize_text(r.description)
    return {"restaurant": {"id": r.id, "name": r.name, "cuisine": r.cuisine, "is_open": r.is_open,
                           "rating": r.rating, "distance_km": round(dist, 1), "description": desc,
                           **({"description_flagged": True} if flagged else {})},
            "total_dishes": len(all_d), "hidden_unsafe_for_profile": len(all_d) - len(safe),
            "matching": len(shown), "dishes": [dish_view(d, dist) for d in shown[:limit]]}
