"""Live order tracking over Server-Sent Events.

Single source of truth = the existing `notifications` table: a row is written in the SAME transaction as every real
order transition (place / expire / accept / advance / cancel), unique per (order, status), with an increasing id.
The stream just reads that table, so it works across several backend workers (no in-process broadcaster), and the
notification id doubles as the SSE event id for `Last-Event-ID` replay. Nothing here changes order state except the
same idempotent `orders.advance()` reconcile that polling already performs."""
import asyncio
import json
import time
from collections import Counter
from typing import AsyncIterator, Awaitable, Callable
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from ..core.db import SessionLocal
from ..core.errors import DomainError
from ..models import Notification, Order
from . import orders

POLL_SECONDS = 1.0
HEARTBEAT_SECONDS = 15.0
MAX_STREAM_SECONDS = 300.0           # client simply reconnects (with Last-Event-ID) after this
MAX_STREAMS_PER_USER = 8
TERMINAL = ("DELIVERED", "CANCELLED")
OPEN_STREAMS: Counter = Counter()    # per-user live connections on this worker (observability + cap + cleanup tests)


def frame(event: str, data: dict | None = None, event_id: int | None = None, comment: str | None = None) -> str:
    if comment is not None:
        return f": {comment}\n\n"
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def _poll(uid: str, oid: str | None, after: int):
    """One short DB session: reconcile time-driven transitions, then read new events + current views."""
    with SessionLocal() as db:
        stmt = select(Order).where(Order.user_id == uid)
        if oid:
            stmt = stmt.where(Order.id == oid)
        else:
            stmt = stmt.where(Order.status.in_(orders.ACTIVE))
        rows = list(db.scalars(stmt.order_by(Order.created_at.desc()).limit(30)))
        try:
            changed = False
            for o in rows:
                changed |= orders.advance(db, o)
            if changed:
                db.commit()
        except IntegrityError:           # the simulator recorded the same transition first
            db.rollback()
            rows = list(db.scalars(stmt.order_by(Order.created_at.desc()).limit(30)))
        q = select(Notification).where(Notification.user_id == uid, Notification.id > after)
        if oid:
            q = q.where(Notification.order_id == oid)
        else:
            q = q.where(Notification.order_id.in_([o.id for o in rows] or [""]))
        evs = list(db.scalars(q.order_by(Notification.id)))
        views = {o.id: orders.order_view(o) for o in rows}
        missing = {e.order_id for e in evs} - set(views)
        for oid2 in missing:             # user stream: an order that just left the ACTIVE set (delivered/cancelled)
            o = db.get(Order, oid2)
            if o and o.user_id == uid:
                views[oid2] = orders.order_view(o)
        latest = db.scalar(select(func.max(Notification.id)).where(Notification.user_id == uid,
                           *( [Notification.order_id == oid] if oid else [])))
        return views, [(e.id, e.order_id, e.status, e.message, e.created_at.isoformat() + "Z") for e in evs], latest or 0


def check_access(uid: str, oid: str | None) -> None:
    if oid is None:
        return
    with SessionLocal() as db:
        o = db.get(Order, oid)
        if not o or o.user_id != uid:
            raise DomainError("ORDER_NOT_FOUND", f"No order {oid}", 404)


def _event(eid, order_id, status, message, at, views) -> str:
    return frame("status", {"order_id": order_id, "status": status, "message": message, "at": at,
                            "order": views.get(order_id)}, eid)


async def event_stream(uid: str, oid: str | None, last_event_id: int | None,
                       is_disconnected: Callable[[], Awaitable[bool]] | None = None,
                       poll_s: float | None = None, max_s: float | None = None,
                       heartbeat_s: float | None = None) -> AsyncIterator[str]:
    """Yields SSE frames. oid=None streams every active order of the user. Always cleans up its connection slot."""
    poll_s = POLL_SECONDS if poll_s is None else poll_s
    max_s = MAX_STREAM_SECONDS if max_s is None else max_s
    heartbeat_s = HEARTBEAT_SECONDS if heartbeat_s is None else heartbeat_s
    if OPEN_STREAMS[uid] >= MAX_STREAMS_PER_USER:
        raise DomainError("TOO_MANY_STREAMS", "Too many live connections; close another tab", 429)
    OPEN_STREAMS[uid] += 1
    try:
        start = last_beat = time.monotonic()
        cursor = last_event_id or 0
        views, evs, latest = await asyncio.to_thread(_poll, uid, oid, cursor)
        # 1) replay anything missed since Last-Event-ID (a first connect has nothing to replay: snapshot only)
        if last_event_id is not None:
            for eid, o_id, st, msg, at in evs:
                yield _event(eid, o_id, st, msg, at, views)
                cursor = max(cursor, eid)
        cursor = max(cursor, latest)
        # 2) current snapshot; its id lets a reconnect resume exactly here
        if oid:
            yield frame("snapshot", {"order": views.get(oid)}, cursor or None)
            if views.get(oid) and views[oid]["status"] in TERMINAL:
                yield frame("end", {"reason": "terminal"})
                return
        else:
            yield frame("snapshot", {"orders": list(views.values())}, cursor or None)
        while True:
            await asyncio.sleep(poll_s)
            if is_disconnected is not None and await is_disconnected():
                return
            now = time.monotonic()
            if now - start > max_s:
                yield frame("reconnect", {"after": cursor})
                return
            views, evs, _ = await asyncio.to_thread(_poll, uid, oid, cursor)
            for eid, o_id, st, msg, at in evs:
                yield _event(eid, o_id, st, msg, at, views)
                cursor = max(cursor, eid)
                last_beat = now
            if oid and views.get(oid) and views[oid]["status"] in TERMINAL and evs:
                yield frame("end", {"reason": "terminal"})
                return
            if now - last_beat >= heartbeat_s:
                yield frame("", comment="ping")
                last_beat = now
    finally:
        OPEN_STREAMS[uid] -= 1
        if OPEN_STREAMS[uid] <= 0:
            del OPEN_STREAMS[uid]
