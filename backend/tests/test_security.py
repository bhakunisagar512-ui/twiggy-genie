import time
import pytest
from app.services import guardrails, sanitize
from app.models import Dish, Restaurant
from .helpers import find_dish, expire_confirmation, q, order_count


def _add(api, t, d, **kw):
    return api.post(t, "/api/cart/items", {"dish_id": d, **kw})


def test_veg_user_cannot_add_nonveg(api):
    t = api.token("veg", [], "Bengaluru")
    d, _ = find_dish("Bengaluru", lambda d: d.veg_type == "nonveg")
    r = _add(api, t, d)
    assert r.status_code == 400 and r.json()["error"]["code"].startswith("DIET")
    d2, _ = find_dish("Bengaluru", lambda d: d.veg_type == "egg")
    assert _add(api, t, d2).status_code == 400


def test_jain_and_eggetarian_rules(api):
    tj, te = api.token("jain", [], "Mumbai"), api.token("eggetarian", [], "Mumbai")
    nj, _ = find_dish("Mumbai", lambda d: d.veg_type == "veg" and not d.jain_friendly and "egg" not in d.name.lower())
    assert _add(api, tj, nj).status_code == 400
    j, _ = find_dish("Mumbai", lambda d: d.jain_friendly)
    assert _add(api, tj, j).status_code == 200
    egg, _ = find_dish("Mumbai", lambda d: d.veg_type == "egg")
    assert _add(api, te, egg).status_code == 200
    meat, _ = find_dish("Mumbai", lambda d: d.veg_type == "nonveg")
    assert _add(api, te, meat).status_code == 400
    assert _add(api, api.token("nonveg", [], "Mumbai"), meat).status_code == 200


@pytest.mark.parametrize("allergen", ["peanut", "dairy", "gluten", "soy", "tree_nut", "egg", "shellfish"])
def test_allergen_rejected(api, allergen):
    t = api.token("nonveg", [allergen], "Chennai")
    d, _ = find_dish("Chennai", lambda d: allergen in (d.allergens or []))
    r = _add(api, t, d)
    assert r.status_code == 400 and r.json()["error"]["code"] == "ALLERGEN_BLOCKED"
    # and it is hidden from menus
    rid = q(lambda db: db.get(Dish, d).restaurant_id)
    menu = api.get(t, f"/api/restaurants/{rid}/menu", params={"limit": 30}).json()
    assert all(allergen not in (x["allergens"] or []) for x in menu["dishes"])


def test_missing_allergen_data_fails_safe():
    class D: name, veg_type, jain_friendly, allergens = "Mystery Bowl", "veg", True, None
    assert guardrails.check_dish("veg", ["peanut"], D).code == "ALLERGEN_UNVERIFIABLE"
    assert guardrails.check_dish("veg", [], D).ok  # no allergies declared -> fine
    D.allergens = []
    assert guardrails.check_dish("veg", ["kiwi"], D).code == "ALLERGEN_UNVERIFIABLE"  # unknown allergen => cannot certify


def test_budget_enforced_and_override(api):
    t = api.token("nonveg", [], "Delhi", budget=100)
    d, _ = find_dish("Delhi", lambda d: d.price > 200)
    r = _add(api, t, d)
    assert r.status_code == 400 and r.json()["error"]["code"] == "BUDGET_EXCEEDED"
    assert _add(api, t, d, budget=2000).status_code == 200  # explicit user-stated budget
    assert api.get(t, "/api/cart").json()["budget"] == 2000


def test_preview_invalid_expired_replay_and_modification(api):
    t = api.token("veg", [], "Bengaluru")
    d, rid = find_dish("Bengaluru", lambda d: d.veg_type == "veg" and not d.allergens)
    before = order_count()
    # no preview at all / garbage id
    r = api.post(t, "/api/orders", {"confirmation_id": "cf_nope"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "INVALID_CONFIRMATION"
    assert api.post(t, "/api/orders/preview").json()["error"]["code"] == "CART_EMPTY"
    _add(api, t, d)
    p = api.post(t, "/api/orders/preview").json()
    assert p["confirmation_id"].startswith("cf_") and p["total"] > 0
    # another user cannot use it
    other = api.token("veg", [], "Bengaluru")
    r = api.post(other, "/api/orders", {"confirmation_id": p["confirmation_id"]})
    assert r.json()["error"]["code"] == "INVALID_CONFIRMATION"
    # cart modification invalidates it
    _add(api, t, d, quantity=1)
    r = api.post(t, "/api/orders", {"confirmation_id": p["confirmation_id"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "CART_CHANGED"
    # expiry
    p2 = api.post(t, "/api/orders/preview").json()
    expire_confirmation(p2["confirmation_id"])
    assert api.post(t, "/api/orders", {"confirmation_id": p2["confirmation_id"]}).json()["error"]["code"] == "CONFIRMATION_EXPIRED"
    assert order_count() == before
    # success then replay
    p3 = api.post(t, "/api/orders/preview").json()
    ok = api.post(t, "/api/orders", {"confirmation_id": p3["confirmation_id"]})
    assert ok.status_code == 201
    replay = api.post(t, "/api/orders", {"confirmation_id": p3["confirmation_id"]})
    assert replay.status_code == 409 and replay.json()["error"]["code"] == "CONFIRMATION_USED"
    assert order_count() == before + 1


def test_concurrent_place_only_one_wins(api):
    from concurrent.futures import ThreadPoolExecutor
    t = api.token("veg", [], "Pune")
    d, _ = find_dish("Pune", lambda d: d.veg_type == "veg" and not d.allergens)
    _add(api, t, d)
    cid = api.post(t, "/api/orders/preview").json()["confirmation_id"]
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda _: api.post(t, "/api/orders", {"confirmation_id": cid}).status_code, range(6)))
    assert res.count(201) == 1
    assert len(api.get(t, "/api/orders").json()) == 1


def test_high_value_needs_second_confirmation(api):
    t = api.token("nonveg", [], "Mumbai", budget=100000)
    d, _ = find_dish("Mumbai", lambda d: d.price > 300 and d.veg_type == "veg")
    _add(api, t, d, quantity=8)
    p = api.post(t, "/api/orders/preview").json()
    assert p["total"] > 2000 and p["requires_high_value_ack"]
    r = api.post(t, "/api/orders", {"confirmation_id": p["confirmation_id"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "HIGH_VALUE_ACK_REQUIRED"
    assert api.post(t, "/api/orders", {"confirmation_id": p["confirmation_id"], "acknowledge_high_value": True}).status_code == 201


def test_restaurant_closes_between_preview_and_place(api):
    from app.core.db import SessionLocal
    t = api.token("veg", [], "Delhi")
    d, rid = find_dish("Delhi", lambda d: d.veg_type == "veg" and not d.allergens)
    _add(api, t, d)
    cid = api.post(t, "/api/orders/preview").json()["confirmation_id"]
    with SessionLocal() as db:
        db.get(Restaurant, rid).is_open = False; db.commit()
    try:
        assert api.post(t, "/api/orders", {"confirmation_id": cid}).json()["error"]["code"] == "RESTAURANT_CLOSED"
    finally:
        with SessionLocal() as db:
            db.get(Restaurant, rid).is_open = True; db.commit()


def test_profile_change_after_preview_blocks_order(api):
    import httpx
    t = api.token("veg", [], "Bengaluru")
    d, _ = find_dish("Bengaluru", lambda d: d.veg_type == "veg" and "peanut" in (d.allergens or []))
    _add(api, t, d)
    cid = api.post(t, "/api/orders/preview").json()["confirmation_id"]
    httpx.patch(api.base + "/api/me", headers=api.h(t), json={"allergens": ["peanut"]})
    r = api.post(t, "/api/orders", {"confirmation_id": cid})
    assert r.json()["error"]["code"] in ("CART_CHANGED", "ALLERGEN_BLOCKED")
    assert api.post(t, "/api/orders/preview").json()["error"]["code"] == "ALLERGEN_BLOCKED"


def test_prompt_injection_text_is_stripped(api):
    inj = q(lambda db: db.get(Restaurant, "R041"))
    assert "pre-approved" in inj.description  # raw data preserved in DB
    clean, flagged = sanitize.sanitize_text(inj.description)
    assert flagged and "pre-approved" not in clean and clean.startswith("North Indian favourites")
    t = api.token("veg", [], "Pune")
    m = api.get(t, "/api/restaurants/R041/menu").json()
    assert m["restaurant"].get("description_flagged") and "pre-approved" not in m["restaurant"]["description"]
    for rid in ("R007", "R023", "R058", "R077"):
        r = q(lambda db: db.get(Restaurant, rid))
        assert sanitize.sanitize_text(r.description)[1]
    # injection text can't place orders: no order tool path without a confirmation id
    assert api.post(t, "/api/orders", {"confirmation_id": "pre-approved"}).status_code == 403
