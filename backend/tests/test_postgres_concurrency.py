"""Concurrency tests for the order state machine against a REAL PostgreSQL database.

Skipped unless TEST_POSTGRES_URL points at an isolated database whose name contains "test" (a guard so this
can never be aimed at production by accident). Example:
    TEST_POSTGRES_URL=postgresql://user:pass@localhost:5432/twiggy_test pytest tests/test_postgres_concurrency.py

The module migrates (Alembic 0001..head) and seeds that database itself, then drives the real service functions
(`orders.cancel / expire / advance_all / accept / simulate_restaurant_acceptance`) from many threads, each with its
own connection/transaction, so row locking and conditional UPDATEs are exercised by PostgreSQL, not SQLite.
"""
import os
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

PG = os.environ.get("TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not PG, reason="set TEST_POSTGRES_URL to an isolated PostgreSQL *test* database")

from app.core.config import get_settings  # noqa: E402
from app.core.db import make_engine  # noqa: E402
from app.core.errors import DomainError  # noqa: E402
from app.models import Dish, Notification, Order, Restaurant, User  # noqa: E402
from app.services import auth, cart as cart_svc, orders as svc  # noqa: E402

ROUNDS = 4
THREADS = 6


@pytest.fixture(scope="module")
def Session():
    u = make_url(PG)
    assert "test" in (u.database or ""), "refusing to run: database name must contain 'test'"
    assert u.drivername.startswith("postgres"), "TEST_POSTGRES_URL must be PostgreSQL"
    from scripts.seed import seed
    seed(PG)                                  # alembic upgrade head (0001..0003) + seed on real PostgreSQL
    eng = make_engine(PG)
    assert eng.dialect.name == "postgresql"
    yield sessionmaker(bind=eng, expire_on_commit=False)
    eng.dispose()


@pytest.fixture(autouse=True)
def _settings():
    s = get_settings()
    old = (s.sim_step_seconds, s.sim_accept_seconds)
    s.sim_step_seconds, s.sim_accept_seconds = 60, 15
    yield
    s.sim_step_seconds, s.sim_accept_seconds = old


def _dish(S):
    with S() as db:
        for r in db.scalars(select(Restaurant).where(Restaurant.city == "Bengaluru", Restaurant.is_open.is_(True)).order_by(Restaurant.id)):
            for d in r.dishes:
                if d.veg_type == "veg" and d.price <= 250 and d.allergens == []:
                    return d.id


def new_order(S):
    """A real order for a fresh user, through the real cart -> preview -> place services."""
    with S() as db:
        u = auth.create_eval_user(db, "veg", [], "Bengaluru", 500)
        cart_svc.add_item(db, u, _dish(S), 1)
        pv = svc.preview(db, u)
        o = svc.place(db, u, pv["confirmation_id"])
        return u.id, o["order_id"]


def set_deadline(S, oid, delta_seconds):
    with S() as db:
        db.get(Order, oid).cancellation_deadline = datetime.now(timezone.utc) + timedelta(seconds=delta_seconds)
        db.commit()


def snapshot(S, oid):
    with S() as db:
        o = db.get(Order, oid)
        notes = [n.status for n in db.scalars(select(Notification).where(Notification.order_id == oid).order_by(Notification.id))]
        return o.status, [h["status"] for h in o.history], notes, o.accepted_at, o.status_changed_at, o.cancellation_deadline


def run_parallel(fns):
    """Start all callables together; return list of ('ok', value) / ('err', exception)."""
    bar, out = threading.Barrier(len(fns)), [None] * len(fns)

    def wrap(i, fn):
        bar.wait()
        try:
            out[i] = ("ok", fn())
        except Exception as e:  # noqa: BLE001 - losers may raise DomainError / IntegrityError; the test judges them
            out[i] = ("err", e)
    ts = [threading.Thread(target=wrap, args=(i, f)) for i, f in enumerate(fns)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert all(o is not None for o in out), "a worker hung"
    return out


def cancel_fn(S, uid, oid):
    def f():
        with S() as db:
            return svc.cancel(db, db.get(User, uid), oid)["status"]
    return f


def accept_fn(S, oid):
    def f():
        with S() as db:
            return svc.accept(db, oid, "test")["status"]
    return f


def worker_fn(S):
    def f():
        with S() as db:
            try:
                n = svc.advance_all(db)
                n += svc.simulate_restaurant_acceptance(db)
                return n
            except IntegrityError:        # a concurrent worker recorded the same transition first -> this txn rolls back
                db.rollback()
                return -1
    return f


def assert_consistent(S, oid):
    """The persisted history and the notifications must agree and contain no duplicates."""
    status, hist, notes, _, _, _ = snapshot(S, oid)
    assert len(hist) == len(set(hist)), f"duplicate history entries {hist}"
    assert len(notes) == len(set(notes)), f"duplicate notifications {notes}"
    assert set(notes) == set(hist), (hist, notes)
    assert hist[-1] == status
    assert not ({"CANCELLED", "ACCEPTED"} <= set(hist)), hist     # never both cancelled and accepted
    return status, hist


def codes(results):
    return [r[1].code if r[0] == "err" and isinstance(r[1], DomainError) else ("EXC:" + type(r[1]).__name__ if r[0] == "err" else r[1]) for r in results]


def test_runs_on_postgres(Session):
    with Session() as db:
        assert db.execute(text("select version()")).scalar().startswith("PostgreSQL")
        assert db.execute(text("select version_num from alembic_version")).scalar() == "0004"   # head: 0004 adds user_preferences
        cols = {r[0]: (r[1], r[2]) for r in db.execute(text(
            "select column_name, data_type, is_nullable from information_schema.columns where table_name='orders' and column_name in ('cancellation_deadline','accepted_at')"))}
        assert cols == {"cancellation_deadline": ("timestamp with time zone", "YES"), "accepted_at": ("timestamp with time zone", "YES")}


def test_cancel_vs_expiry_at_the_boundary(Session):
    """Deadline passes while cancel and reconcile (expiry) workers hammer the same order."""
    for _ in range(ROUNDS):
        uid, oid = new_order(Session)
        set_deadline(Session, oid, 0.6)
        stop = time.time() + 1.4

        def hammer_cancel():
            wins = 0
            while time.time() < stop:
                try:
                    with Session() as db:
                        svc.cancel(db, db.get(User, uid), oid)
                        wins += 1
                except DomainError:
                    pass
                time.sleep(0.01)
            return wins

        def hammer_expire():
            while time.time() < stop:
                with Session() as db:
                    o = db.get(Order, oid)
                    svc.advance(db, o)
                    db.commit()
                time.sleep(0.01)

        res = run_parallel([hammer_cancel, hammer_cancel, hammer_cancel, hammer_expire, hammer_expire, hammer_expire])
        assert [r[0] for r in res] == ["ok"] * 6, codes(res)
        status, hist = assert_consistent(Session, oid)
        assert status in ("CANCELLED", "AWAITING_ACCEPTANCE")
        _, _, _, _, changed, deadline = snapshot(Session, oid)
        if status == "CANCELLED":                  # a cancel only counts if it really happened before the deadline
            assert svc._aware(changed) < svc._aware(deadline), (changed, deadline)
            assert hist == ["PLACED", "CANCELLED"]
        else:
            assert hist == ["PLACED", "AWAITING_ACCEPTANCE"]


def test_cancel_after_deadline_always_rejected_even_unreconciled(Session):
    for _ in range(ROUNDS):
        uid, oid = new_order(Session)
        set_deadline(Session, oid, -1)               # window over, status still PLACED in the database
        assert snapshot(Session, oid)[0] == "PLACED"
        res = run_parallel([cancel_fn(Session, uid, oid) for _ in range(THREADS)])
        assert set(codes(res)) == {"CANCELLATION_WINDOW_EXPIRED"}, codes(res)
        status, hist = assert_consistent(Session, oid)
        assert (status, hist) == ("AWAITING_ACCEPTANCE", ["PLACED", "AWAITING_ACCEPTANCE"])


def test_cancel_vs_acceptance(Session):
    for _ in range(ROUNDS):
        # window over: acceptance wins, every cancel is rejected
        uid, oid = new_order(Session)
        set_deadline(Session, oid, -1)
        res = run_parallel([cancel_fn(Session, uid, oid) for _ in range(3)] + [accept_fn(Session, oid) for _ in range(3)])
        c = codes(res)
        # every cancel is rejected: "window expired" if it ran first, "already accepted" if acceptance committed first
        assert set(c[:3]) <= {"CANCELLATION_WINDOW_EXPIRED", "ORDER_ALREADY_ACCEPTED"} and c[3:] == ["ACCEPTED"] * 3, c
        assert assert_consistent(Session, oid) == ("ACCEPTED", ["PLACED", "AWAITING_ACCEPTANCE", "ACCEPTED"])
        # window still open: acceptance is refused, cancellation wins (idempotently)
        uid, oid = new_order(Session)
        res = run_parallel([cancel_fn(Session, uid, oid) for _ in range(3)] + [accept_fn(Session, oid) for _ in range(3)])
        c = codes(res)
        assert c[:3] == ["CANCELLED"] * 3 and set(c[3:]) <= {"NOT_AWAITING_ACCEPTANCE", "ORDER_CANCELLED"}, c
        assert assert_consistent(Session, oid) == ("CANCELLED", ["PLACED", "CANCELLED"])


def test_duplicate_cancellation(Session):
    for _ in range(ROUNDS):
        uid, oid = new_order(Session)
        res = run_parallel([cancel_fn(Session, uid, oid) for _ in range(THREADS)])
        assert codes(res) == ["CANCELLED"] * THREADS
        assert assert_consistent(Session, oid) == ("CANCELLED", ["PLACED", "CANCELLED"])


def test_duplicate_acceptance(Session):
    for _ in range(ROUNDS):
        uid, oid = new_order(Session)
        set_deadline(Session, oid, -1)
        res = run_parallel([accept_fn(Session, oid) for _ in range(THREADS)])
        assert codes(res) == ["ACCEPTED"] * THREADS
        assert assert_consistent(Session, oid) == ("ACCEPTED", ["PLACED", "AWAITING_ACCEPTANCE", "ACCEPTED"])
        assert snapshot(Session, oid)[3] is not None


def test_multiple_workers_same_transitions(Session):
    """Several simulator workers run the same reconcile/accept/advance pass over orders at different stages."""
    s = get_settings()
    s.sim_accept_seconds = 0
    for _ in range(ROUNDS):
        ids = []
        _, a = new_order(Session); set_deadline(Session, a, -1); ids.append(a)                 # window over, not yet reconciled
        _, b = new_order(Session); set_deadline(Session, b, -1); ids.append(b)
        with Session() as db:
            svc.advance(db, db.get(Order, b)); db.commit()                                        # awaiting acceptance
        _, c = new_order(Session); set_deadline(Session, c, -1); ids.append(c)
        with Session() as db:
            svc.advance(db, db.get(Order, c)); db.commit()
        _accept = accept_fn(Session, c); _accept()                                                # accepted, one step old
        with Session() as db:
            db.get(Order, c).status_changed_at -= timedelta(seconds=121); db.commit()
        res = run_parallel([worker_fn(Session) for _ in range(4)])
        assert all(r[0] == "ok" for r in res), codes(res)
        with Session() as db:                                                                     # one settled pass afterwards
            svc.advance_all(db); svc.simulate_restaurant_acceptance(db)
        for oid in ids:
            status, hist = assert_consistent(Session, oid)
            order_ok = [h for h in hist]
            assert order_ok == [x for x in ["PLACED", "AWAITING_ACCEPTANCE", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"] if x in hist], hist
        assert "AWAITING_ACCEPTANCE" in snapshot(Session, a)[1] and snapshot(Session, a)[2].count("AWAITING_ACCEPTANCE") == 1


def test_database_rejects_duplicate_notifications(Session):
    uid, oid = new_order(Session)
    with Session() as db:
        db.add(Notification(user_id=uid, order_id=oid, status="PLACED", message="dup"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    assert snapshot(Session, oid)[2] == ["PLACED"]
