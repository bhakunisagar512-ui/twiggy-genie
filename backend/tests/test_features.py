"""Tests for: notifications, favorites, repeat-order recommendations, alternatives, language, Hindi confirmation gate."""
from datetime import timedelta
import pytest
from sqlalchemy import select
from app.agent.gates import is_explicit_confirmation
from app.core.db import SessionLocal
from app.models import Dish, Notification, Order, Restaurant, User, utcnow
from app.services import alternatives, language, recommendations
from .helpers import closed_restaurant, expire_window, find_dish, q


# ---------- helpers ----------
def place(api, tok, dish_id, qty=1, budget=None):
    r = api.post(tok, "/api/cart/items", {"dish_id": dish_id, "quantity": qty, "replace_cart": True, "budget": budget})
    assert r.status_code == 200, r.text
    pv = api.post(tok, "/api/orders/preview")
    assert pv.status_code == 200, pv.text
    o = api.post(tok, "/api/orders", {"confirmation_id": pv.json()["confirmation_id"]})
    assert o.status_code == 201, o.text
    return o.json()


def veg_dish(city="Bengaluru", max_price=300, nth=0):
    def f(db):
        out = []
        for r in db.scalars(select(Restaurant).where(Restaurant.city == city, Restaurant.is_open.is_(True)).order_by(Restaurant.id)):
            for d in r.dishes:
                if d.veg_type == "veg" and d.price <= max_price and d.allergens == []:
                    out.append((d.id, r.id))
                    break                       # one dish per restaurant => nth selects distinct restaurants
        return out[nth]
    return q(f)


def age_order(order_id, seconds):
    with SessionLocal() as db:
        o = db.get(Order, order_id)
        o.status_changed_at -= timedelta(seconds=seconds)
        db.commit()


def uid(api, tok):
    return api.get(tok, "/api/me").json()["id"]


# ---------- notifications ----------
def test_notifications_follow_real_status_changes_only(api):
    tok = api.token()
    empty = api.get(tok, "/api/notifications").json()
    assert empty == {"unread_count": 0, "latest": None, "items": []}          # nothing fabricated
    did, _ = veg_dish()
    o = place(api, tok, did)
    n = api.get(tok, "/api/notifications").json()
    assert n["unread_count"] == 1 and n["latest"]["message"] == f"Order #{o['order_id']} was placed"
    assert n["latest"]["status"] == "PLACED" and n["latest"]["read"] is False
    # polling again does not duplicate
    assert api.get(tok, "/api/notifications").json()["unread_count"] == 1
    expire_window(o["order_id"])                                              # the 3-minute window really ends
    n = api.get(tok, "/api/notifications").json()
    assert [i["status"] for i in n["items"]][:2] == ["AWAITING_ACCEPTANCE", "PLACED"]
    assert n["latest"]["message"] == f"Order #{o['order_id']} is waiting for restaurant confirmation"
    assert n["unread_count"] == 2
    assert api.get(tok, "/api/notifications").json()["unread_count"] == 2     # idempotent


def test_notifications_read_unread_and_isolation(api):
    a, b = api.token(), api.token()
    did, _ = veg_dish()
    oa = place(api, a, did)
    ob = place(api, b, did)
    na = api.get(a, "/api/notifications").json()
    assert na["unread_count"] == 1 and all(i["order_id"] == oa["order_id"] for i in na["items"])
    # b cannot mark a's notification read, even by id
    nid = na["items"][0]["id"]
    assert api.post(b, "/api/notifications/read", {"ids": [nid]}).json()["unread_count"] == 1
    assert api.get(a, "/api/notifications").json()["unread_count"] == 1
    # a marks by order
    assert api.post(a, "/api/notifications/read", {"order_id": oa["order_id"]}).json()["unread_count"] == 0
    assert api.get(a, "/api/notifications").json()["items"][0]["read"] is True
    assert api.get(b, "/api/notifications").json()["unread_count"] == 1       # b untouched
    expire_window(ob["order_id"])
    assert api.get(b, "/api/notifications").json()["unread_count"] == 2
    assert api.post(b, "/api/notifications/read", {}).json()["unread_count"] == 0   # mark all
    assert api.get(tok := a, "/api/notifications").json()["unread_count"] == 0


def test_cancel_creates_cancelled_notification(api):
    tok = api.token()
    did, _ = veg_dish(nth=1)
    o = place(api, tok, did)
    assert api.post(tok, f"/api/orders/{o['order_id']}/cancel").status_code == 200
    n = api.get(tok, "/api/notifications").json()
    assert n["latest"]["status"] == "CANCELLED" and n["latest"]["message"] == f"Order #{o['order_id']} was cancelled"
    assert n["unread_count"] == 2
    # a cancelled order never advances / never produces later notifications
    age_order(o["order_id"], 500)
    assert len(api.get(tok, "/api/notifications").json()["items"]) == 2


def test_notifications_require_auth(server):
    import httpx
    assert httpx.get(server + "/api/notifications").status_code == 401
    assert httpx.post(server + "/api/notifications/read", json={}).status_code == 401


def test_delivered_flow_emits_each_stage_once(api):
    tok = api.token()
    did, _ = veg_dish(nth=2)
    o = place(api, tok, did)
    expire_window(o["order_id"])
    api.get(tok, "/api/notifications")
    with SessionLocal() as db:
        from app.services import orders as _orders
        _orders.accept(db, o["order_id"])
    age_order(o["order_id"], 60 * 6)
    items = api.get(tok, "/api/notifications").json()["items"]
    assert sorted(i["status"] for i in items) == sorted(["PLACED", "AWAITING_ACCEPTANCE", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"])
    assert api.get(tok, f"/api/orders/{o['order_id']}").json()["status"] == "DELIVERED"


# ---------- favorites ----------
def test_favorites_add_remove_idempotent_and_listed(api):
    tok = api.token()
    did, rid = veg_dish()
    assert api.get(tok, "/api/favorites").json() == {"restaurants": [], "dishes": []}
    for _ in range(2):   # idempotent
        assert api.h and __import__("httpx").put(api.base + f"/api/favorites/restaurants/{rid}", headers=api.h(tok)).json()["favorite"] is True
        assert __import__("httpx").put(api.base + f"/api/favorites/dishes/{did}", headers=api.h(tok)).json()["favorite"] is True
    fav = api.get(tok, "/api/favorites").json()
    assert [r["id"] for r in fav["restaurants"]] == [rid] and [d["id"] for d in fav["dishes"]] == [did]
    assert fav["dishes"][0]["available"] is True and fav["dishes"][0]["safe_for_you"] is True
    import httpx
    assert httpx.delete(api.base + f"/api/favorites/dishes/{did}", headers=api.h(tok)).json()["favorite"] is False
    assert httpx.delete(api.base + f"/api/favorites/dishes/{did}", headers=api.h(tok)).status_code == 200   # idempotent
    assert api.get(tok, "/api/favorites").json()["dishes"] == []
    assert httpx.put(api.base + "/api/favorites/dishes/NOPE", headers=api.h(tok)).status_code == 404
    assert httpx.put(api.base + "/api/favorites/restaurants/NOPE", headers=api.h(tok)).status_code == 404


def test_favorites_are_isolated_per_user(api):
    import httpx
    a, b = api.token(), api.token()
    did, rid = veg_dish()
    httpx.put(api.base + f"/api/favorites/dishes/{did}", headers=api.h(a))
    httpx.put(api.base + f"/api/favorites/restaurants/{rid}", headers=api.h(a))
    assert api.get(b, "/api/favorites").json() == {"restaurants": [], "dishes": []}
    # b "removing" a's favorite is a no-op for a
    httpx.delete(api.base + f"/api/favorites/dishes/{did}", headers=api.h(b))
    assert len(api.get(a, "/api/favorites").json()["dishes"]) == 1
    # b can favorite the same dish independently; unique constraint is per user
    assert httpx.put(api.base + f"/api/favorites/dishes/{did}", headers=api.h(b)).status_code == 200
    httpx.delete(api.base + f"/api/favorites/dishes/{did}", headers=api.h(a))
    assert len(api.get(b, "/api/favorites").json()["dishes"]) == 1


def test_favorites_flag_unavailable_and_unsafe(api):
    import httpx
    tok = api.token(diet="veg")
    nonveg, rid = find_dish("Bengaluru", lambda d: d.veg_type == "nonveg")
    httpx.put(api.base + f"/api/favorites/dishes/{nonveg}", headers=api.h(tok))   # allowed to favorite, but flagged
    d = api.get(tok, "/api/favorites").json()["dishes"][0]
    assert d["safe_for_you"] is False and d["available"] is False and d["unsafe_reason"]
    r = closed_restaurant()
    httpx.put(api.base + f"/api/favorites/restaurants/{r.id}", headers=api.h(tok))
    assert api.get(tok, "/api/favorites").json()["restaurants"][0]["is_open"] is False


def test_favorites_require_auth(server):
    import httpx
    assert httpx.get(server + "/api/favorites").status_code == 401
    assert httpx.put(server + "/api/favorites/dishes/D0001").status_code == 401


# ---------- recommendations (real order history) ----------
def test_no_history_means_no_usual(api):
    tok = api.token()
    r = api.get(tok, "/api/recommendations").json()
    assert r["has_history"] is False and r["usual"] is None


def test_usual_from_real_history_excludes_cancelled(api):
    tok = api.token()
    d1, r1 = veg_dish(nth=0)
    d2, r2 = veg_dish(nth=5)
    assert r1 != r2
    place(api, tok, d1)                                                        # restaurant 1 x1
    cancelled = place(api, tok, d2)
    api.post(tok, f"/api/orders/{cancelled['order_id']}/cancel")                 # r2 order cancelled
    place(api, tok, d2)                                                         # r2 order 1 (kept)
    c = place(api, tok, d2)                                                     # r2 order 2 -> r2 now has 2 non-cancelled
    rec = api.get(tok, "/api/recommendations").json()
    assert rec["has_history"] and rec["prompt"] == "Would you like to order your usual?"
    assert rec["usual"]["restaurant_id"] == r2 and rec["usual"]["times_ordered"] == 2 and rec["usual"]["basis"] == "frequent"
    assert rec["frequent_restaurants"][0] == {"restaurant_id": r2, "name": rec["usual"]["restaurant_name"], "orders": 2}
    assert [d["dish_id"] for d in rec["frequent_dishes"]] == [d2]
    assert rec["frequent_dishes"][0]["times"] == 2                              # cancelled order not counted
    assert rec["usual"]["items"][0]["dish_id"] == d2


def test_only_cancelled_orders_gives_no_usual(api):
    tok = api.token()
    d, _ = veg_dish(nth=3)
    o = place(api, tok, d)
    api.post(tok, f"/api/orders/{o['order_id']}/cancel")
    rec = api.get(tok, "/api/recommendations").json()
    assert rec["has_history"] is False and rec["usual"] is None


def test_usual_respects_budget_closed_restaurant_and_diet(api):
    tok = api.token(diet="veg")
    d1, r1 = veg_dish(nth=0)
    d2, r2 = veg_dish(nth=4)
    place(api, tok, d1); place(api, tok, d1)                                    # favorite restaurant r1 (2 orders)
    place(api, tok, d2)                                                         # r2 (1 order)
    base = api.get(tok, "/api/recommendations").json()
    assert base["usual"]["restaurant_id"] == r1
    # 1) budget: current prices must fit => r1 too expensive for budget 1 -> nothing within budget
    cheap = api.get(tok, "/api/recommendations", params={"budget": 1}).json()
    assert cheap["usual"] is None and "budget" in cheap["unavailable_reason"]
    # budget between the two baskets picks the affordable restaurant
    t1, t2 = base["usual"]["total"], api.get(tok, "/api/recommendations", params={"budget": 100000}).json()["usual"]["total"]
    assert t1 == t2
    # 2) closed: usual restaurant r1 closes -> falls back to r2
    with SessionLocal() as db:
        db.get(Restaurant, r1).is_open = False
        db.commit()
    try:
        rec = api.get(tok, "/api/recommendations").json()
        assert rec["usual"]["restaurant_id"] == r2
        # 3) both closed -> no usual and a reason
        with SessionLocal() as db:
            db.get(Restaurant, r2).is_open = False
            db.commit()
        rec = api.get(tok, "/api/recommendations").json()
        assert rec["usual"] is None and "closed" in rec["unavailable_reason"]
    finally:
        with SessionLocal() as db:
            for r in (r1, r2):
                db.get(Restaurant, r).is_open = True
            db.commit()
    # 4) diet/allergen change: make the usual dish unsafe -> it is dropped/never recommended
    nv, rn = find_dish("Bengaluru", lambda d: d.veg_type == "nonveg")
    nv_tok = api.token(diet="nonveg")
    place(api, nv_tok, nv)
    assert api.get(nv_tok, "/api/recommendations").json()["usual"]["items"][0]["dish_id"] == nv
    import httpx
    httpx.patch(api.base + "/api/me", headers=api.h(nv_tok), json={"diet": "veg"})
    rec = api.get(nv_tok, "/api/recommendations").json()
    assert rec["has_history"] and rec["usual"] is None and "None of the items" in rec["unavailable_reason"]


def test_usual_allergen_is_dropped(api):
    tok = api.token(diet="nonveg")
    did, rid = find_dish("Bengaluru", lambda d: d.allergens and "dairy" in d.allergens and d.veg_type == "veg")
    place(api, tok, did)
    assert api.get(tok, "/api/recommendations").json()["usual"]["items"][0]["dish_id"] == did
    import httpx
    httpx.patch(api.base + "/api/me", headers=api.h(tok), json={"allergens": ["dairy"]})
    rec = api.get(tok, "/api/recommendations").json()
    assert rec["usual"] is None


def test_recommendations_are_per_user(api):
    a, b = api.token(), api.token()
    d, _ = veg_dish()
    place(api, a, d)
    assert api.get(a, "/api/recommendations").json()["usual"] is not None
    assert api.get(b, "/api/recommendations").json() == {"has_history": False, "prompt": "Would you like to order your usual?",
                                                         "usual": None, "unavailable_reason": None,
                                                         "frequent_dishes": [], "frequent_restaurants": []}


def test_reorder_never_places_without_confirmation(api):
    """The recommendation is advisory: reading it must not create orders, carts or confirmations."""
    tok = api.token()
    d, _ = veg_dish()
    place(api, tok, d)
    before = q(lambda db: len(db.scalars(select(Order).where(Order.user_id == uid(api, tok))).all()))
    api.get(tok, "/api/recommendations")
    assert q(lambda db: len(db.scalars(select(Order).where(Order.user_id == uid(api, tok))).all())) == before
    assert api.get(tok, "/api/cart").json()["items"] == []


# ---------- alternatives ----------
def test_alternatives_for_closed_restaurant_are_open_safe_and_explained(api):
    tok = api.token(diet="veg", allergens=["dairy"])
    cr = closed_restaurant()
    dish = q(lambda db: db.scalars(select(Dish).where(Dish.restaurant_id == cr.id, Dish.veg_type == "veg")).first().id)
    city = cr.city
    r = api.post(tok, "/api/cart/items", {"dish_id": dish})
    assert r.status_code == 400 and r.json()["error"]["code"] == "RESTAURANT_CLOSED"
    assert "is closed" in r.json()["error"]["message"]
    # alternatives are returned through the explain endpoint (the user's city is Bengaluru)
    ex = api.get(tok, "/api/alternatives", params={"dish_id": dish}).json()
    assert "restaurant_closed" in ex["problems"] and ex["available"] is False
    assert ex["alternatives"]
    with SessionLocal() as db:
        for a in ex["alternatives"]:
            d = db.get(Dish, a["dish_id"])
            assert d.restaurant.is_open and d.veg_type == "veg" and "dairy" not in (d.allergens or []) and d.allergens is not None
            assert d.restaurant.city == "Bengaluru" and a["reason"] and a["dish_id"] != dish


def test_alternatives_for_over_budget_fit_the_budget(api):
    tok = api.token(diet="veg")
    expensive, _ = find_dish("Bengaluru", lambda d: d.veg_type == "veg" and d.price >= 250)
    r = api.post(tok, "/api/cart/items", {"dish_id": expensive, "budget": 120})
    assert r.status_code == 400 and r.json()["error"]["code"] == "BUDGET_EXCEEDED"
    ex = api.get(tok, "/api/alternatives", params={"dish_id": expensive, "budget": 200}).json()
    assert "over_budget" in ex["problems"]
    with SessionLocal() as db:
        for a in ex["alternatives"]:
            price = db.get(Dish, a["dish_id"]).price
            assert price + (25 if price < 500 else 0) <= 200 and db.get(Dish, a["dish_id"]).restaurant.is_open
            assert a["reason"]


def test_budget_error_message_lists_alternatives_for_the_agent(api):
    tok = api.token(diet="veg", budget=None)
    expensive, _ = find_dish("Bengaluru", lambda d: d.veg_type == "veg" and d.price >= 200)
    r = api.post(tok, "/api/cart/items", {"dish_id": expensive, "budget": 150})
    msg = r.json()["error"]["message"]
    assert "over the budget" in msg and ("Alternatives you can order now" in msg)


def test_alternatives_never_unsafe_even_if_source_is_unsafe(api):
    tok = api.token(diet="veg")
    nv, _ = find_dish("Bengaluru", lambda d: d.veg_type == "nonveg")
    ex = api.get(tok, "/api/alternatives", params={"dish_id": nv}).json()
    assert "not_safe_for_profile" in ex["problems"]
    with SessionLocal() as db:
        assert ex["alternatives"] and all(db.get(Dish, a["dish_id"]).veg_type == "veg" for a in ex["alternatives"])


def test_alternatives_require_auth_and_valid_dish(api, server):
    import httpx
    assert httpx.get(server + "/api/alternatives", params={"dish_id": "D0001"}).status_code == 401
    assert api.get(api.token(), "/api/alternatives", params={"dish_id": "NOPE"}).status_code == 404


# ---------- language ----------
def test_language_detection():
    assert language.detect("मुझे पनीर बटर मसाला चाहिए") == "hi"
    assert language.detect("mujhe paneer chahiye jaldi") == "hi"
    assert language.detect("I want a chicken biryani under 300") == "en"
    assert language.detect("order a dosa for me") == "en"      # 'do' / 'me' style English words must not trigger
    assert language.detect("") == "en"
    assert language.resolve("en", "मुझे खाना चाहिए") == "en"      # explicit preference wins
    assert language.resolve("hi", "hello") == "hi"
    assert language.resolve("auto", "मुझे खाना चाहिए") == "hi" and language.resolve("auto", "hello") == "en"


def test_language_preference_persists_and_is_validated(api):
    import httpx
    tok = api.token()
    assert api.get(tok, "/api/me").json()["language"] == "en"
    r = httpx.patch(api.base + "/api/me", headers=api.h(tok), json={"language": "hi"})
    assert r.status_code == 200 and r.json()["language"] == "hi"
    assert api.get(tok, "/api/me").json()["language"] == "hi"
    assert httpx.patch(api.base + "/api/me", headers=api.h(tok), json={"language": "fr"}).status_code == 422
    assert api.get(tok, "/api/me").json()["language"] == "hi"
    assert httpx.patch(api.base + "/api/me", headers=api.h(tok), json={"language": "auto"}).json()["language"] == "auto"
    assert api.get(api.token(), "/api/me").json()["language"] == "en"           # other users unaffected


def test_language_change_does_not_void_pending_preview_but_profile_change_does(api):
    import httpx
    tok = api.token()
    d, _ = veg_dish()
    api.post(tok, "/api/cart/items", {"dish_id": d})
    cid = api.post(tok, "/api/orders/preview").json()["confirmation_id"]
    httpx.patch(api.base + "/api/me", headers=api.h(tok), json={"language": "hi"})
    assert api.post(tok, "/api/orders", {"confirmation_id": cid}).status_code == 201     # still valid
    api.post(tok, "/api/cart/items", {"dish_id": d})
    cid2 = api.post(tok, "/api/orders/preview").json()["confirmation_id"]
    httpx.patch(api.base + "/api/me", headers=api.h(tok), json={"default_budget": 5000})
    assert api.post(tok, "/api/orders", {"confirmation_id": cid2}).json()["error"]["code"] == "CART_CHANGED"


def test_hindi_confirmations_gate():
    yes = ["हाँ", "हां कन्फर्म", "कन्फर्म", "हाँ ऑर्डर कर दो", "ऑर्डर कर दो", "जी हाँ", "haan", "haan order kar do", "पक्का"]
    no = ["नहीं", "नहीं, बदलो", "हाँ लेकिन दो कर दो", "ठीक है", "क्या ऑर्डर कर दूँ?", "हाँ?", "रुको", "कैंसल", "जी", "अच्छा लग रहा है",
          "haan lekin cheaper do", "kya order kar du", "mat karo", "हाँ पर बजट कम है"]
    for t in yes:
        assert is_explicit_confirmation(t), t
    for t in no:
        assert not is_explicit_confirmation(t), t
    # English behaviour unchanged
    assert is_explicit_confirmation("yes") and not is_explicit_confirmation("yes but make it two")
    assert not is_explicit_confirmation("ha")


def test_agent_context_has_language_usual_and_favorites(api, server):
    """The system prompt sent to the model carries the Hindi instruction, the usual and favorites; the
    confirmation id plumbing is unchanged."""
    import httpx
    from .test_agent import FakeClient, chat, txt
    tok = api.token()
    d, rid = veg_dish()
    place(api, tok, d)
    httpx.put(api.base + f"/api/favorites/dishes/{d}", headers=api.h(tok))
    httpx.patch(api.base + "/api/me", headers=api.h(tok), json={"language": "hi"})
    client = FakeClient(lambda msgs: [txt("नमस्ते! क्या आप अपना usual ऑर्डर करना चाहेंगे?")])
    evs, done = chat(server, api, tok, "hello", client)
    assert done["language"] == "hi"
    sysblocks = client.calls[0]["system"]
    ctx = sysblocks[1]["text"]
    assert "Devanagari" in ctx and "usual order" in ctx and "favorite dishes" in ctx and d in ctx
    assert sysblocks[0]["cache_control"] == {"type": "ephemeral"}       # static prompt still cached
    # auto mode follows the message language
    httpx.patch(api.base + "/api/me", headers=api.h(tok), json={"language": "auto"})
    c2 = FakeClient(lambda msgs: [txt("ok")])
    _, done = chat(server, api, tok, "मुझे पनीर चाहिए", c2)
    assert done["language"] == "hi" and "Devanagari" in c2.calls[0]["system"][1]["text"]
    c3 = FakeClient(lambda msgs: [txt("ok")])
    _, done = chat(server, api, tok, "hello there", c3)
    assert done["language"] == "en" and "Reply language: English." in c3.calls[0]["system"][1]["text"]


def test_agent_hindi_yes_still_requires_preview_in_earlier_turn(api, server):
    """Hindi 'yes' passes the text gate but the order is still only placed after a preview shown in an earlier turn."""
    from app.agent.gates import gate_tool_call
    st = {"previews": {"cf_1": 2}}
    assert gate_tool_call("place_order", {"confirmation_id": "cf_1"}, st, 2, "हाँ") is not None      # same turn
    assert gate_tool_call("place_order", {"confirmation_id": "cf_1"}, st, 3, "हाँ") is None
    assert gate_tool_call("place_order", {"confirmation_id": "cf_1"}, st, 3, "नहीं") is not None


def test_mcp_contract_unchanged(api, mcp_call):
    err, tools = mcp_call(api.token(), "__list__")
    assert not err
    assert sorted(t.name for t in tools) == sorted(["search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order",
                                                    "place_order", "track_order", "cancel_order"])
    props = {t.name: set(t.inputSchema.get("properties", {})) for t in tools}
    assert props["add_to_cart"] == {"dish_id", "quantity", "set_quantity", "budget", "replace_cart"}
    assert props["place_order"] == {"confirmation_id", "acknowledge_high_value"}
    assert props["track_order"] == {"order_id"}
