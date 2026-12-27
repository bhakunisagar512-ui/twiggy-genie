"""G3 live order tracking over SSE: auth, isolation, snapshot, replay, real pushes, cleanup, fallback."""
import asyncio
import json
import threading
import time
import httpx
import pytest
from sqlalchemy import func, select
from app.core.db import SessionLocal
from app.models import Notification
from app.services import live, orders as svc
from .helpers import expire_window
from .test_features import place, veg_dish


def parse(lines):
    """Turn SSE lines into frames: {id, event, data}."""
    frames, cur = [], {}
    for ln in lines:
        if ln == "":
            if cur.get("event"):
                frames.append(cur)
            cur = {}
        elif ln.startswith(":"):
            continue
        else:
            k, _, v = ln.partition(": ")
            cur[k] = json.loads(v) if k == "data" else v
    return frames


def read_stream(api, tok, path, headers=None, timeout=20):
    h = {**api.h(tok), **(headers or {})}
    with httpx.stream("GET", api.base + path, headers=h, timeout=timeout) as r:
        assert r.status_code == 200, r.read()
        return parse(list(r.iter_lines()))


def cancelled_order(api, tok, nth=0):
    o = place(api, tok, veg_dish(nth=nth)[0])
    assert api.post(tok, f"/api/orders/{o['order_id']}/cancel").status_code == 200
    return o["order_id"]


class Live:
    """Background SSE client collecting frames; close() drops the connection like a navigating browser."""
    def __init__(self, api, tok, path, headers=None):
        self.frames, self.stop, self.raw = [], threading.Event(), []
        self.path, self.api, self.h = path, api, {**api.h(tok), **(headers or {})}
        self.t = threading.Thread(target=self.run, daemon=True)
        self.t.start()

    def run(self):
        cur = []
        with httpx.stream("GET", self.api.base + self.path, headers=self.h, timeout=30) as r:
            self.status = r.status_code
            for ln in r.iter_lines():
                cur.append(ln)
                if ln == "":
                    self.frames.extend(parse(cur))
                    cur = []
                if self.stop.is_set():
                    return

    def wait(self, pred, secs=12):
        end = time.time() + secs
        while time.time() < end:
            if pred(self.frames):
                return True
            time.sleep(0.1)
        return False

    def close(self):
        self.stop.set()
        self.t.join(8)


def statuses(frames):
    return [f["data"]["status"] for f in frames if f["event"] == "status"]


def test_requires_authentication_and_hides_other_users_orders(api):
    a, b = api.token(), api.token()
    o = place(api, a, veg_dish(nth=0)[0])
    assert httpx.get(api.base + f"/api/orders/{o['order_id']}/events").status_code == 401
    assert httpx.get(api.base + "/api/orders/events").status_code == 401
    assert httpx.get(api.base + f"/api/orders/{o['order_id']}/events", headers=api.h("bad.token.here")).status_code == 401
    r = httpx.get(api.base + f"/api/orders/{o['order_id']}/events", headers=api.h(b))
    assert r.status_code == 404 and "TW" not in r.json()["error"]["message"].replace(o["order_id"], "")
    assert httpx.get(api.base + "/api/orders/NOPE1234/events", headers=api.h(a)).status_code == 404


def test_snapshot_then_end_for_a_finished_order_and_polling_endpoint_still_works(api):
    tok = api.token()
    oid = cancelled_order(api, tok, nth=1)
    frames = read_stream(api, tok, f"/api/orders/{oid}/events")
    assert [f["event"] for f in frames] == ["snapshot", "end"]
    snap = frames[0]["data"]["order"]
    assert snap["order_id"] == oid and snap["status"] == "CANCELLED" and "server_time" in snap
    assert api.get(tok, f"/api/orders/{oid}").json()["status"] == "CANCELLED"     # polling fallback unchanged


def test_reconnect_replays_only_missed_events(api):
    tok = api.token()
    oid = cancelled_order(api, tok, nth=2)
    with SessionLocal() as db:
        ids = list(db.scalars(select(Notification.id).where(Notification.order_id == oid).order_by(Notification.id)))
    assert len(ids) == 2                                                        # PLACED, CANCELLED
    full = read_stream(api, tok, f"/api/orders/{oid}/events", {"Last-Event-ID": "0"})
    assert statuses(full) == ["PLACED", "CANCELLED"] and [f["id"] for f in full if f["event"] == "status"] == [str(i) for i in ids]
    part = read_stream(api, tok, f"/api/orders/{oid}/events", {"Last-Event-ID": str(ids[0])})
    assert statuses(part) == ["CANCELLED"]
    none = read_stream(api, tok, f"/api/orders/{oid}/events", {"Last-Event-ID": str(ids[1])})
    assert statuses(none) == []
    via_query = read_stream(api, tok, f"/api/orders/{oid}/events?last={ids[0]}")
    assert statuses(via_query) == ["CANCELLED"]
    assert read_stream(api, tok, f"/api/orders/{oid}/events")[0]["id"] == str(ids[1])   # snapshot id resumes here


def test_real_pushes_in_order_without_duplicates_and_cleanup(api):
    tok = api.token()
    o = place(api, tok, veg_dish(nth=3)[0])
    oid = o["order_id"]
    uid = api.get(tok, "/api/me").json()["id"]
    c = Live(api, tok, f"/api/orders/{oid}/events")
    try:
        assert c.wait(lambda f: any(x["event"] == "snapshot" for x in f))
        assert c.frames[0]["data"]["order"]["status"] == "PLACED" and live.OPEN_STREAMS[uid] == 1
        expire_window(oid)                                                      # deadline passes (server clock)
        assert c.wait(lambda f: "AWAITING_ACCEPTANCE" in statuses(f)), c.frames
        with SessionLocal() as db:
            svc.accept(db, oid, "test")
        assert c.wait(lambda f: "ACCEPTED" in statuses(f)), c.frames
        ev = [f for f in c.frames if f["event"] == "status"]
        assert statuses(c.frames) == ["AWAITING_ACCEPTANCE", "ACCEPTED"]
        assert ev[-1]["data"]["order"]["status"] == "ACCEPTED" and ev[-1]["data"]["order"]["accepted_at"]
        ids = [int(f["id"]) for f in ev]
        assert ids == sorted(set(ids))                                          # strictly increasing, no duplicates
    finally:
        c.close()
    end = time.time() + 8
    while time.time() < end and live.OPEN_STREAMS.get(uid):
        time.sleep(0.2)
    assert not live.OPEN_STREAMS.get(uid)                                       # connection slot released
    with SessionLocal() as db:                                                  # streaming added no extra notifications
        rows = db.execute(select(Notification.status, func.count()).where(Notification.order_id == oid).group_by(Notification.status)).all()
    assert all(n == 1 for _, n in rows) and {s for s, _ in rows} == {"PLACED", "AWAITING_ACCEPTANCE", "ACCEPTED"}


def test_cancel_during_window_is_pushed_and_closes_stream(api):
    tok = api.token()
    oid = place(api, tok, veg_dish(nth=4)[0])["order_id"]
    c = Live(api, tok, f"/api/orders/{oid}/events")
    try:
        assert c.wait(lambda f: any(x["event"] == "snapshot" for x in f))
        assert api.post(tok, f"/api/orders/{oid}/cancel").status_code == 200
        assert c.wait(lambda f: "CANCELLED" in statuses(f) and any(x["event"] == "end" for x in f))
    finally:
        c.close()
    assert c.frames[-1]["event"] == "end"


def test_user_stream_covers_multiple_orders_and_never_leaks_other_users(api):
    a, b = api.token(), api.token()
    o1 = place(api, a, veg_dish(nth=5)[0])["order_id"]
    o2 = place(api, a, veg_dish(nth=6)[0])["order_id"]
    other = place(api, b, veg_dish(nth=0)[0])["order_id"]
    ca, cb = Live(api, a, "/api/orders/events"), Live(api, b, "/api/orders/events")
    try:
        assert ca.wait(lambda f: any(x["event"] == "snapshot" for x in f))
        assert cb.wait(lambda f: any(x["event"] == "snapshot" for x in f))
        snap_a = [x for x in ca.frames if x["event"] == "snapshot"][0]["data"]["orders"]
        assert {o["order_id"] for o in snap_a} == {o1, o2}
        expire_window(o1)
        expire_window(o2)
        expire_window(other)
        assert ca.wait(lambda f: sum(1 for x in f if x["event"] == "status") >= 2)
        assert cb.wait(lambda f: sum(1 for x in f if x["event"] == "status") >= 1)
        assert {f["data"]["order_id"] for f in ca.frames if f["event"] == "status"} == {o1, o2}
        assert {f["data"]["order_id"] for f in cb.frames if f["event"] == "status"} == {other}
        assert other not in json.dumps(ca.frames) and o1 not in json.dumps(cb.frames)
    finally:
        ca.close()
        cb.close()


def test_event_stream_unit_cleanup_heartbeat_and_connection_cap(api):
    tok = api.token()
    uid = api.get(tok, "/api/me").json()["id"]
    oid = place(api, tok, veg_dish(nth=1)[0])["order_id"]

    async def run():
        calls = {"n": 0}

        async def gone():
            calls["n"] += 1
            return calls["n"] > 2                    # client disconnects after two polls
        out = [f async for f in live.event_stream(uid, oid, None, gone, poll_s=0.05, heartbeat_s=0.01)]
        return out
    out = asyncio.run(run())
    assert out[0].startswith("id: ") and "event: snapshot" in out[0]
    assert not live.OPEN_STREAMS.get(uid)            # slot released on disconnect

    async def aborted():                             # consumer stops iterating early (e.g. cancelled task)
        g = live.event_stream(uid, oid, None, None, poll_s=0.05)
        await g.__anext__()
        assert live.OPEN_STREAMS[uid] == 1
        await g.aclose()
    asyncio.run(aborted())
    assert not live.OPEN_STREAMS.get(uid)
    live.OPEN_STREAMS[uid] = live.MAX_STREAMS_PER_USER
    try:
        r = httpx.get(api.base + f"/api/orders/{oid}/events", headers=api.h(tok))
        assert r.status_code == 429
    finally:
        del live.OPEN_STREAMS[uid]


def test_max_duration_emits_reconnect_hint(api):
    tok = api.token()
    uid = api.get(tok, "/api/me").json()["id"]
    oid = place(api, tok, veg_dish(nth=2)[0])["order_id"]

    async def run():
        return [f async for f in live.event_stream(uid, oid, None, None, poll_s=0.05, max_s=0.2)]
    out = asyncio.run(run())
    assert "event: reconnect" in out[-1]
