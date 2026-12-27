"""3-minute cancellation window + explicit restaurant acceptance."""
import threading
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.errors import DomainError
from app.models import Notification, Order
from app.services import orders as svc
from .helpers import expire_window
from .test_features import place, veg_dish


def _order(api, tok=None, nth=0):
    tok = tok or api.token()
    did, _ = veg_dish(nth=nth)
    return tok, place(api, tok, did)


def _row(oid):
    with SessionLocal() as db:
        o = db.get(Order, oid)
        db.expunge(o)
        return o


def _notifs(oid):
    with SessionLocal() as db:
        return [n.status for n in db.scalars(select(Notification).where(Notification.order_id == oid).order_by(Notification.id))]


def _accept(oid, source="test"):
    with SessionLocal() as db:
        return svc.accept(db, oid, source)


def _cancel_err(api, tok, oid):
    r = api.post(tok, f"/api/orders/{oid}/cancel")
    assert r.status_code == 409, r.text
    return r.json()["error"]["code"]


# 1
def test_deadline_is_exactly_three_minutes_after_placement(api):
    tok, o = _order(api)
    row = _row(o["order_id"])
    assert (svc._aware(row.cancellation_deadline) - svc._aware(row.created_at)) == timedelta(seconds=180)
    assert o["status"] == "PLACED" and o["cancellable"] is True
    assert 170 <= o["cancel_seconds_remaining"] <= 180
    assert o["cancellation_deadline"].endswith("Z") and o["server_time"].endswith("Z")
    d = datetime.fromisoformat(o["cancellation_deadline"].replace("Z", "+00:00"))
    assert d.tzinfo is not None and (d - datetime.now(timezone.utc)).total_seconds() <= 180


# 2
def test_cancel_before_deadline_succeeds_and_is_idempotent(api):
    tok, o = _order(api)
    r = api.post(tok, f"/api/orders/{o['order_id']}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED" and r.json()["cancellable"] is False
    assert api.post(tok, f"/api/orders/{o['order_id']}/cancel").json()["status"] == "CANCELLED"
    assert _notifs(o["order_id"]) == ["PLACED", "CANCELLED"]            # no duplicate


# 3
def test_cancel_fails_exactly_at_deadline(api, monkeypatch):
    tok, o = _order(api)
    dl = svc._aware(_row(o["order_id"]).cancellation_deadline)
    monkeypatch.setattr(svc, "_now", lambda: dl)
    assert _cancel_err(api, tok, o["order_id"]) == "CANCELLATION_WINDOW_EXPIRED"
    assert _row(o["order_id"]).status == "AWAITING_ACCEPTANCE"
    monkeypatch.undo()


# 4
def test_cancel_fails_after_deadline_even_if_status_still_placed(api):
    tok, o = _order(api)
    expire_window(o["order_id"])
    assert _row(o["order_id"]).status == "PLACED"                       # not reconciled yet
    assert _cancel_err(api, tok, o["order_id"]) == "CANCELLATION_WINDOW_EXPIRED"
    assert _row(o["order_id"]).status == "AWAITING_ACCEPTANCE"


# 5 + 6
def test_expiry_moves_to_awaiting_and_never_prepares(api):
    tok, o = _order(api)
    expire_window(o["order_id"])
    cur = api.get(tok, f"/api/orders/{o['order_id']}").json()
    assert cur["status"] == "AWAITING_ACCEPTANCE" and cur["cancellable"] is False and cur["accepted_at"] is None
    assert [h["status"] for h in cur["history"]] == ["PLACED", "AWAITING_ACCEPTANCE"]
    with SessionLocal() as db:                                           # even long after, with the timers running
        x = db.get(Order, o["order_id"])
        x.status_changed_at -= timedelta(days=1)
        db.commit()
        svc.advance_all(db)
    assert _row(o["order_id"]).status == "AWAITING_ACCEPTANCE"
    assert _notifs(o["order_id"]) == ["PLACED", "AWAITING_ACCEPTANCE"]


# 7
def test_explicit_acceptance_moves_to_accepted(api):
    tok, o = _order(api)
    expire_window(o["order_id"])
    v = _accept(o["order_id"])
    assert v["status"] == "ACCEPTED" and v["accepted_at"].endswith("Z")
    assert [h["status"] for h in v["history"]] == ["PLACED", "AWAITING_ACCEPTANCE", "ACCEPTED"]
    assert _cancel_err(api, tok, o["order_id"]) == "ORDER_ALREADY_ACCEPTED"


# 8
def test_acceptance_rejected_for_cancelled_and_within_window(api):
    tok, o = _order(api)
    with pytest.raises(DomainError) as e:
        _accept(o["order_id"])                                           # still inside the window
    assert e.value.code == "NOT_AWAITING_ACCEPTANCE" and _row(o["order_id"]).status == "PLACED"
    api.post(tok, f"/api/orders/{o['order_id']}/cancel")
    with pytest.raises(DomainError) as e:
        _accept(o["order_id"])
    assert e.value.code == "ORDER_CANCELLED" and _row(o["order_id"]).status == "CANCELLED"


# 9
def test_duplicate_acceptance_is_idempotent(api):
    tok, o = _order(api)
    expire_window(o["order_id"])
    first = _accept(o["order_id"])
    second = _accept(o["order_id"])
    assert second["status"] == "ACCEPTED" and second["accepted_at"] == first["accepted_at"]
    assert _notifs(o["order_id"]).count("ACCEPTED") == 1
    assert len(second["history"]) == 3


# 10
def test_concurrent_cancel_and_accept_never_conflict(api):
    for i in range(6):
        tok, o = _order(api, nth=i)
        oid = o["order_id"]
        if i % 2:
            expire_window(oid, seconds_past=0)                           # boundary: window just ended
        out, bar = {}, threading.Barrier(2)

        def run(name, fn):
            bar.wait()
            try:
                with SessionLocal() as db:
                    out[name] = fn(db)
            except DomainError as e:
                out[name] = e.code

        ts = [threading.Thread(target=run, args=("cancel", lambda db: svc.cancel(db, _user(db, tok), oid)["status"])),
              threading.Thread(target=run, args=("accept", lambda db: svc.accept(db, oid)["status"]))]
        [t.start() for t in ts]; [t.join() for t in ts]
        row = _row(oid)
        statuses = [h["status"] for h in row.history]
        assert not ({"CANCELLED", "ACCEPTED"} <= set(statuses)), (out, statuses)
        assert row.status in ("CANCELLED", "ACCEPTED", "PLACED")
        assert (row.status == "ACCEPTED") == (row.accepted_at is not None)
        assert len(_notifs(oid)) == len(set(_notifs(oid)))


def _user(db, tok):
    import jwt
    from app.models import User
    return db.get(User, jwt.decode(tok, options={"verify_signature": False})["sub"])


# 11
def test_mcp_cancel_follows_same_rules(api, mcp_call):
    tok, o = _order(api)
    err, res = mcp_call(tok, "cancel_order", {"order_id": o["order_id"]})
    assert not err and res["status"] == "CANCELLED"
    tok2, o2 = _order(api, nth=1)
    expire_window(o2["order_id"])
    err, msg = mcp_call(tok2, "cancel_order", {"order_id": o2["order_id"]})
    assert err and "cancellation window" in msg
    _accept(o2["order_id"])
    err, msg = mcp_call(tok2, "cancel_order", {"order_id": o2["order_id"]})
    assert err and "accepted" in msg
    err, res = mcp_call(tok2, "track_order", {"order_id": o2["order_id"]})
    assert not err and res["status"] == "ACCEPTED" and res["accepted_at"]


# 12
def test_legacy_orders_without_deadline_stay_safe(api):
    tok, o = _order(api)
    with SessionLocal() as db:
        db.get(Order, o["order_id"]).cancellation_deadline = None
        db.commit()
    cur = api.get(tok, f"/api/orders/{o['order_id']}").json()
    assert cur["cancellation_deadline"] is None and cur["cancellable"] is False and cur["cancel_seconds_remaining"] == 0
    assert _cancel_err(api, tok, o["order_id"]) == "CANNOT_CANCEL"
    assert _row(o["order_id"]).cancellation_deadline is None             # no window was invented
    assert api.get(tok, "/api/notifications").status_code == 200


def test_cancel_is_user_isolated(api):
    tok, o = _order(api)
    assert api.post(api.token(), f"/api/orders/{o['order_id']}/cancel").status_code == 404
    assert _row(o["order_id"]).status == "PLACED"


# internal acceptance endpoint / simulator
def test_internal_accept_endpoint_is_locked_down(api):
    s = get_settings()
    tok, o = _order(api)
    expire_window(o["order_id"])
    url = f"{api.base}/api/internal/orders/{o['order_id']}/accept"
    assert httpx.post(url).status_code == 404                            # disabled by default
    s.internal_api_token = "t" * 32
    try:
        assert httpx.post(url).status_code == 403
        assert httpx.post(url, headers={"X-Internal-Token": "wrong"}).status_code == 403
        assert httpx.post(url, headers=api.h(tok)).status_code == 403    # a user JWT is not enough
        assert _row(o["order_id"]).status != "ACCEPTED"
        r = httpx.post(url, headers={"X-Internal-Token": "t" * 32})
        assert r.status_code == 200 and r.json()["status"] == "ACCEPTED"
    finally:
        s.internal_api_token = ""


def test_simulated_restaurant_accepts_only_after_awaiting_and_delay(api):
    s = get_settings()
    tok, o = _order(api)
    s.sim_accept_seconds = 0
    try:
        with SessionLocal() as db:
            svc.simulate_restaurant_acceptance(db)
        assert _row(o["order_id"]).status == "PLACED"                    # window still open: nothing happens
        expire_window(o["order_id"])
        api.get(tok, f"/api/orders/{o['order_id']}")
        s.sim_accept_seconds = 3600
        with SessionLocal() as db:
            svc.simulate_restaurant_acceptance(db)
        assert _row(o["order_id"]).status == "AWAITING_ACCEPTANCE"       # restaurant hasn't answered yet
        s.sim_accept_seconds = 0
        with SessionLocal() as db:
            svc.simulate_restaurant_acceptance(db)
        assert _row(o["order_id"]).status == "ACCEPTED"
    finally:
        s.sim_accept_seconds = 15


# 14
def test_confirmation_is_still_single_use_and_previewed(api):
    tok = api.token()
    did, _ = veg_dish()
    api.post(tok, "/api/cart/items", {"dish_id": did, "replace_cart": True})
    assert api.post(tok, "/api/orders", {"confirmation_id": "cf_nope"}).status_code == 403
    cid = api.post(tok, "/api/orders/preview").json()["confirmation_id"]
    assert api.post(tok, "/api/orders", {"confirmation_id": cid}).status_code == 201
    r = api.post(tok, "/api/orders", {"confirmation_id": cid})
    assert r.status_code == 409 and r.json()["error"]["code"] == "CONFIRMATION_USED"


def test_accepted_then_preparing_after_one_step_and_one_notification_each(api):
    """Externally visible lifecycle: PLACED -> (AWAITING_ACCEPTANCE) -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED."""
    tok, o = _order(api)
    oid = o["order_id"]
    expire_window(oid)
    _accept(oid)
    assert _row(oid).status == "ACCEPTED"
    with SessionLocal() as db:                                           # one simulator step later (step = 60 s in tests)
        x = db.get(Order, oid)
        x.status_changed_at -= timedelta(seconds=61)
        db.commit()
        svc.advance_all(db)
        svc.advance_all(db)                                              # a second worker pass must not repeat the transition
    assert _row(oid).status == "PREPARING"
    assert [h["status"] for h in _row(oid).history] == ["PLACED", "AWAITING_ACCEPTANCE", "ACCEPTED", "PREPARING"]
    assert _notifs(oid) == ["PLACED", "AWAITING_ACCEPTANCE", "ACCEPTED", "PREPARING"]
