"""G2 preference memory: learning, persistence, controls, isolation, safety priority."""
import pytest
from sqlalchemy import select
from app.core.db import SessionLocal
from app.models import Dish, Notification, Restaurant, User, UserPreference
from app.services import auth, preferences, recommendations
from app.agent import runner
from .test_features import place, veg_dish


def uid(api, tok):
    return api.get(tok, "/api/me").json()["id"]


def prefs(api, tok):
    r = api.get(tok, "/api/preferences")
    assert r.status_code == 200, r.text
    return r.json()


def test_no_history_means_empty_memory_and_no_invented_suggestions(api):
    p = prefs(api, api.token())
    assert p["learned"]["orders_considered"] == 0 and p["learned"]["restaurants"] == []
    assert p["suggestions"] == [] and p["explicit"] == {"likes": [], "dislikes": []}
    assert "diet, allergens and budget" in p["note"]


def test_one_order_is_only_emerging_and_not_used_for_suggestions(api):
    tok = api.token()
    place(api, tok, veg_dish(nth=0)[0])
    p = prefs(api, tok)
    assert p["learned"]["orders_considered"] == 1
    assert p["learned"]["restaurants"][0]["strength"] == "emerging"
    assert p["suggestions"] == []                                  # a single order is not a preference
    assert "Remembered preferences" not in preferences.compact_for_agent(*_db_user(uid(api, tok)))


def _db_user(user_id):
    db = SessionLocal()
    return db, db.get(User, user_id)


def test_repeat_orders_become_established_with_frequency_and_explained_suggestion(api):
    tok = api.token()
    did, rid = veg_dish(nth=0)
    for _ in range(2):
        place(api, tok, did)
    p = prefs(api, tok)
    r = p["learned"]["restaurants"][0]
    assert r["restaurant_id"] == rid and r["orders"] == 2 and r["strength"] == "established"
    assert p["learned"]["dishes"][0]["times"] == 2 and p["learned"]["cuisines"][0]["orders"] == 2
    assert p["learned"]["typical_order_total"]["median"] > 0 and p["learned"]["veg_share"] == 1.0
    s = p["suggestions"][0]
    assert s["restaurant_id"] == rid and "ordered" in s["reason"]
    db, u = _db_user(uid(api, tok))
    try:
        txt = preferences.compact_for_agent(db, u)
    finally:
        db.close()
    assert "Remembered preferences" in txt and "ALWAYS win" in txt


def test_cancelled_orders_are_never_learned(api):
    tok = api.token()
    did, _ = veg_dish(nth=1)
    o = place(api, tok, did)
    assert api.post(tok, f"/api/orders/{o['order_id']}/cancel").status_code == 200
    assert prefs(api, tok)["learned"]["orders_considered"] == 0


def test_learning_is_idempotent_no_inflation(api):
    tok = api.token()
    place(api, tok, veg_dish(nth=2)[0])
    first = prefs(api, tok)["learned"]
    for _ in range(3):
        again = prefs(api, tok)["learned"]
    assert again == first and again["restaurants"][0]["orders"] == 1


def test_persists_across_sessions_and_is_isolated_between_users(api):
    a = api.token()
    for _ in range(2):
        place(api, a, veg_dish(nth=3)[0])
    api.post  # noqa
    a_id = uid(api, a)
    assert api.get(a, "/api/preferences").status_code == 200
    with SessionLocal() as db:                                     # stored in the DB, not in a session
        assert db.get(UserPreference, a_id).learned["orders_considered"] == 2
    a2 = auth.create_token(a_id)                                   # a brand-new login/session token
    assert prefs(api, a2)["learned"]["orders_considered"] == 2
    b = api.token()
    pb = prefs(api, b)
    assert pb["learned"]["orders_considered"] == 0 and pb["suggestions"] == []
    assert api.get(None or b, "/api/preferences").json()["learned"]["restaurants"] == []


def test_unauthenticated_access_rejected(api):
    import httpx
    for m in ("get", "put", "delete"):
        assert getattr(httpx, m)(api.base + "/api/preferences").status_code == 401


def test_explicit_likes_dislikes_crud_validation_and_conflicts(api):
    tok = api.token()
    r = api.post  # silence
    import httpx
    put = lambda body: httpx.put(api.base + "/api/preferences", headers=api.h(tok), json=body)
    p = put({"likes": ["Biryani", " dosa "], "dislikes": ["Mushroom"]}).json()
    assert p["explicit"] == {"likes": ["biryani", "dosa"], "dislikes": ["mushroom"]}
    p = put({"dislikes": ["biryani"]}).json()                       # newest instruction wins the conflict
    assert p["explicit"] == {"likes": ["dosa"], "dislikes": ["biryani"]}
    assert put({"likes": ["<script>"]}).status_code == 422
    assert put({"likes": ["x" * 41]}).status_code == 422
    assert put({"likes": [f"dish{i}" for i in range(21)]}).status_code == 422
    assert prefs(api, tok)["explicit"]["dislikes"] == ["biryani"]


def test_reset_clears_memory_and_restarts_learning_from_now(api):
    import httpx
    tok = api.token()
    for _ in range(2):
        place(api, tok, veg_dish(nth=4)[0])
    httpx.put(api.base + "/api/preferences", headers=api.h(tok), json={"likes": ["dosa"], "dislikes": ["okra"]})
    r = httpx.delete(api.base + "/api/preferences", headers=api.h(tok))
    assert r.status_code == 200
    p = r.json()
    assert p["learned"]["orders_considered"] == 0 and p["explicit"] == {"likes": [], "dislikes": []} and p["reset_at"]
    assert len(api.get(tok, "/api/orders").json()) == 2             # orders themselves are untouched
    place(api, tok, veg_dish(nth=4)[0])
    assert prefs(api, tok)["learned"]["orders_considered"] == 1     # only post-reset orders count


def test_diet_allergen_dislike_and_budget_override_learned_preferences(api):
    tok = api.token()
    did, rid = veg_dish(nth=5)
    for _ in range(2):
        place(api, tok, did)
    user_id = uid(api, tok)
    assert prefs(api, tok)["suggestions"]
    with SessionLocal() as db:
        name = db.get(Dish, did).name
    import httpx
    # dislike removes that dish from suggestions and from the "usual" basket
    httpx.put(api.base + "/api/preferences", headers=api.h(tok), json={"dislikes": [name.lower()]})
    p = prefs(api, tok)
    assert all(s["dish_id"] != did for s in p["suggestions"])
    rec = api.get(tok, "/api/recommendations").json()
    if rec["usual"]:
        assert all(i["dish_id"] != did for i in rec["usual"]["items"])
    else:
        assert rec["unavailable_reason"]
    # tiny budget: nothing is suggested
    httpx.put(api.base + "/api/preferences", headers=api.h(tok), json={"dislikes": []})
    assert prefs(api, tok)["suggestions"]
    with SessionLocal() as db:
        db.get(User, user_id).default_budget = 5
        db.commit()
    assert prefs(api, tok)["suggestions"] == []
    # closed restaurant: nothing is suggested from it
    with SessionLocal() as db:
        db.get(User, user_id).default_budget = None
        r = db.get(Restaurant, rid)
        r.is_open = False
        db.commit()
    try:
        assert all(s["restaurant_id"] != rid for s in prefs(api, tok)["suggestions"])
    finally:
        with SessionLocal() as db:
            db.get(Restaurant, rid).is_open = True
            db.commit()
    # allergen added to the profile after the history was learned: unsafe dishes never suggested
    with SessionLocal() as db:
        d = db.get(Dish, did)
        d.allergens = ["peanut"]
        u = db.get(User, user_id)
        u.allergens = ["peanut"]
        db.commit()
    try:
        assert all(s["dish_id"] != did for s in prefs(api, tok)["suggestions"])
    finally:
        with SessionLocal() as db:
            db.get(Dish, did).allergens = []
            db.commit()


def test_agent_context_includes_memory_and_prompt_sets_priority(api):
    tok = api.token()
    for _ in range(2):
        place(api, tok, veg_dish(nth=6)[0])
    import httpx
    httpx.put(api.base + "/api/preferences", headers=api.h(tok), json={"dislikes": ["okra"]})
    ctx = runner._context_extra(uid(api, tok))
    assert "Remembered preferences" in ctx and "DISLIKES (never add these): okra" in ctx
    from app.agent.prompts import SYSTEM
    assert "PREFERENCE MEMORY" in SYSTEM and "Never let them override" in SYSTEM
    other = runner._context_extra(uid(api, api.token()))
    assert "Remembered preferences" not in other                     # another user's memory never leaks
