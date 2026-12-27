import time
import jwt
import httpx
from app.core.config import get_settings
from app.services.eta import eta_minutes, haversine_km, travel_minutes
from .helpers import find_dish, closed_dish, q
from app.models import User


def test_eval_token_contract_and_fresh_users(api):
    t1, t2 = api.token("veg", ["peanuts"], "Bengaluru", 500), api.token("veg", ["peanuts"], "Bengaluru", 500)
    assert t1 != t2
    me1, me2 = api.get(t1, "/api/me").json(), api.get(t2, "/api/me").json()
    assert me1["id"] != me2["id"]
    assert me1["diet"] == "veg" and me1["allergens"] == ["peanut"] and me1["default_budget"] == 500 and me1["city"] == "Bengaluru"
    r = httpx.post(api.base + "/api/eval/token", json={"diet": "eggetarian", "allergens": [], "city": "Pune", "budget": 100})
    assert set(r.json()) == {"token"}


def test_register_login_and_profile(api):
    e = f"u{time.time_ns()}@x.com"
    r = httpx.post(api.base + "/api/auth/register", json={"email": e, "password": "longenough1", "diet": "jain", "city": "Pune"})
    assert r.status_code == 201
    assert httpx.post(api.base + "/api/auth/login", json={"email": e, "password": "wrong-password"}).status_code == 401
    tok = httpx.post(api.base + "/api/auth/login", json={"email": e, "password": "longenough1"}).json()["token"]
    p = httpx.patch(api.base + "/api/me", headers=api.h(tok), json={"diet": "eggetarian", "allergens": ["Tree Nuts"], "default_budget": 400})
    assert p.json()["diet"] == "eggetarian" and p.json()["allergens"] == ["tree_nut"]
    assert httpx.patch(api.base + "/api/me", headers=api.h(tok), json={"diet": "pescatarian"}).status_code == 422


def test_invalid_and_expired_token(api):
    assert api.get("garbage", "/api/me").status_code == 401
    assert httpx.get(api.base + "/api/me").status_code == 401
    s = get_settings()
    uid = api.get(api.token(), "/api/me").json()["id"]
    expired = jwt.encode({"sub": uid, "exp": int(time.time()) - 10}, s.jwt_secret_key, algorithm=s.jwt_algorithm)
    r = api.get(expired, "/api/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "TOKEN_EXPIRED"
    forged = jwt.encode({"sub": uid, "exp": int(time.time()) + 999}, "other-secret-other-secret-other-secret", algorithm="HS256")
    assert api.get(forged, "/api/me").status_code == 401


def test_user_isolation(api):
    a, b = api.token(), api.token()
    d, _ = find_dish("Bengaluru", lambda d: d.veg_type == "veg" and not d.allergens)
    assert api.post(a, "/api/cart/items", {"dish_id": d}).status_code == 200
    assert api.get(b, "/api/cart").json()["items"] == []
    prev = api.post(a, "/api/orders/preview").json()
    order = api.post(a, "/api/orders", {"confirmation_id": prev["confirmation_id"]}).json()
    assert api.get(b, f"/api/orders/{order['order_id']}").status_code == 404
    assert api.get(b, "/api/orders").json() == []
    assert api.post(b, f"/api/orders/{order['order_id']}/cancel").status_code == 404


def test_restaurant_search_menu_and_filters(api):
    t = api.token("veg", ["peanut"], "Mumbai")
    r = api.get(t, "/api/restaurants", params={"cuisine": "South Indian", "min_rating": 4.0, "max_price": 400, "limit": 50}).json()
    assert r["count"] > 0
    assert all(x["cuisine"] == "South Indian" and x["rating"] >= 4.0 and x["is_open"] for x in r["restaurants"])
    rid = r["restaurants"][0]["id"]
    m = api.get(t, f"/api/restaurants/{rid}/menu", params={"max_price": 300, "min_spice": 2}).json()
    assert all(d["price"] <= 300 and d["spice"] >= 2 and d["veg_type"] == "veg" and "peanut" not in d["allergens"] for d in m["dishes"])
    assert api.get(t, "/api/restaurants/R999/menu").status_code == 404
    assert api.get(t, "/api/restaurants/R001/menu").status_code == 200  # R001 menu retrievable


def test_eta_formula():
    d = haversine_km(12.9716, 77.5946, 13.04221, 77.61355)
    assert 7 < d < 9
    s = get_settings()
    assert eta_minutes(10, d) == 10 + travel_minutes(d)
    assert travel_minutes(0) == s.handoff_minutes
    assert travel_minutes(30) == 60 + s.handoff_minutes if s.courier_speed_kmph == 30 else True


def test_closed_restaurant_rejected(api):
    city, dish = closed_dish()
    t = api.token("veg", [], city)
    r = api.post(t, "/api/cart/items", {"dish_id": dish})
    assert r.status_code == 400 and r.json()["error"]["code"] == "RESTAURANT_CLOSED"
    assert all(x["is_open"] for x in api.get(t, "/api/restaurants").json()["restaurants"])


def test_cart_math_and_modification(api):
    t = api.token("nonveg", [], "Delhi")
    d1, rid = find_dish("Delhi", lambda d: d.price < 150)
    q_ = lambda db: [x for x in db.get(__import__("app.models", fromlist=["Restaurant"]).Restaurant, rid).dishes if x.id != d1][:2]
    others = [x.id for x in q(q_)]
    api.post(t, "/api/cart/items", {"dish_id": d1, "quantity": 2})
    c = api.post(t, "/api/cart/items", {"dish_id": others[0], "quantity": 1}).json()
    assert c["subtotal"] == sum(i["unit_price"] * i["quantity"] for i in c["items"])
    fee = 0 if c["subtotal"] >= get_settings().free_delivery_above else get_settings().delivery_fee
    assert c["delivery_fee"] == fee and c["total"] == c["subtotal"] + fee and c["eta_min"] > 0
    c = api.post(t, "/api/cart/items", {"dish_id": d1, "quantity": 5, "set_quantity": True}).json()
    assert next(i for i in c["items"] if i["dish_id"] == d1)["quantity"] == 5
    c = httpx.delete(api.base + f"/api/cart/items/{d1}", headers=api.h(t)).json()
    assert all(i["dish_id"] != d1 for i in c["items"])


def test_order_lifecycle_and_cancel(api):
    t = api.token("veg", [], "Pune")
    d, _ = find_dish("Pune", lambda d: d.veg_type == "veg" and not d.allergens)
    api.post(t, "/api/cart/items", {"dish_id": d})
    s = get_settings(); s.sim_step_seconds = 1
    try:
        _lifecycle(api, t, d)
    finally:
        s.sim_step_seconds = 60


def _lifecycle(api, t, d):
    s = get_settings()
    o = api.post(t, "/api/orders", {"confirmation_id": api.post(t, "/api/orders/preview").json()["confirmation_id"]}).json()
    assert o["status"] == "PLACED"
    from .helpers import expire_window
    from app.core.db import SessionLocal
    from app.services import orders as orders_svc
    expire_window(o["order_id"])
    assert api.get(t, f"/api/orders/{o['order_id']}").json()["status"] == "AWAITING_ACCEPTANCE"
    time.sleep(2.2)  # expiry alone never starts preparation
    assert api.get(t, f"/api/orders/{o['order_id']}").json()["status"] == "AWAITING_ACCEPTANCE"
    with SessionLocal() as db:
        orders_svc.accept(db, o["order_id"])
    cur = o
    for _ in range(40):
        time.sleep(0.5)
        cur = api.get(t, f"/api/orders/{o['order_id']}").json()
        if cur["status"] == "DELIVERED":
            break
    assert [h["status"] for h in cur["history"]] == ["PLACED", "AWAITING_ACCEPTANCE", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    r = api.post(t, f"/api/orders/{o['order_id']}/cancel")
    assert r.status_code == 409 and r.json()["error"]["code"] == "CANNOT_CANCEL"
    s.sim_step_seconds = 60
    api.post(t, "/api/cart/items", {"dish_id": d})
    o2 = api.post(t, "/api/orders", {"confirmation_id": api.post(t, "/api/orders/preview").json()["confirmation_id"]}).json()
    assert api.post(t, f"/api/orders/{o2['order_id']}/cancel").json()["status"] == "CANCELLED"
