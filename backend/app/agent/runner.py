"""Persistence + streaming wrapper around the agent loop (one call = one user turn)."""
import asyncio
import logging
from typing import AsyncIterator
from anthropic import AsyncAnthropic
from sqlalchemy import select
from ..core.config import get_settings
from ..core.db import SessionLocal
from ..core.logging import USER_MESSAGES, log_agent_failure
from ..core.mcp_url import validate_mcp_url
from ..models import Conversation, Message, User
from ..services import favorites, language, preferences, recommendations
from .loop import run_turn
from .mcp_client import get_tools, mcp_session
from .prompts import SYSTEM, user_context

log = logging.getLogger("twiggy.agent")
_client: AsyncAnthropic | None = None


def get_client():
    global _client
    if _client is None:
        _client = AsyncAnthropic(api_key=get_settings().anthropic_api_key or None)
    return _client


def build_messages(rows: list[Message], current_turn: int, full_turns: int) -> list[dict]:
    """Recent turns keep full tool exchanges; older turns are collapsed to user text + final answer text."""
    out: list[dict] = []
    for m in rows:
        recent = m.turn > current_turn - full_turns
        if recent:
            out.append({"role": m.role, "content": m.content})
        elif m.role == "user" and isinstance(m.content, str):
            out.append({"role": "user", "content": m.content})
        elif m.role == "assistant" and m.trace is not None:
            text = "".join(b.get("text", "") for b in m.content if b.get("type") == "text")
            out.append({"role": "assistant", "content": text or "(no reply)"})
    return out


def _load(conv_id: str | None, user_id: str):
    with SessionLocal() as db:
        user = db.get(User, user_id)
        conv = db.get(Conversation, conv_id) if conv_id else None
        if conv and conv.user_id != user_id:
            conv = None  # never reveal/borrow another user's conversation
        if not conv:
            conv = Conversation(user_id=user_id)
            db.add(conv)
            db.commit()
        rows = list(db.scalars(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id)))
        db.expunge_all()
        return user, conv, rows


def _context_extra(user_id: str) -> str:
    """Compact, DB-derived hints (usual order, favorites). Best-effort: must never break a chat turn."""
    try:
        with SessionLocal() as db:
            u = db.get(User, user_id)
            return " ".join(x for x in (recommendations.compact_for_agent(db, u), favorites.compact_for_agent(db, u), preferences.compact_for_agent(db, u)) if x)
    except Exception:
        log.warning("context extras unavailable", exc_info=False)
        return ""


def _save(conv_id: str, turn: int, user_text: str, result: dict, state: dict, first: bool):
    with SessionLocal() as db:
        conv = db.get(Conversation, conv_id)
        db.add(Message(conversation_id=conv_id, turn=turn, role="user", content=user_text))
        rows = result["rows"]
        for i, r in enumerate(rows):
            last = i == len(rows) - 1
            db.add(Message(conversation_id=conv_id, turn=turn, role=r["role"], content=r["content"],
                           trace=result["trace"] if last else None))
        conv.state = dict(state)
        if first:
            conv.title = user_text[:60]
        db.commit()


async def stream_chat(user_id: str, token: str, text: str, conversation_id: str | None = None, *, client=None,
                      mcp_url: str | None = None) -> AsyncIterator[dict]:
    s = get_settings()
    q: asyncio.Queue = asyncio.Queue()

    async def emit(event: str, data: dict):
        await q.put({"event": event, "data": data})

    async def work():
        try:
            user, conv, rows = await asyncio.to_thread(_load, conversation_id, user_id)
            await emit("conversation", {"id": conv.id})
            turn = (max((m.turn for m in rows), default=0)) + 1
            state = dict(conv.state or {})
            history = build_messages(rows, turn, s.agent_history_full_turns)
            history.append({"role": "user", "content": text})
            lang = language.resolve(user.language, text)
            extra = await asyncio.to_thread(_context_extra, user_id)
            system = [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}},
                      {"type": "text", "text": user_context(user, next(reversed(state.get("previews", {})), None), lang, extra)}]
            try:
                url = validate_mcp_url(mcp_url or s.mcp_server_url)  # never send the user's token to an unexpected host
                async with mcp_session(url, token) as session:
                    tools = await get_tools(session, url)
                    result = await run_turn(client=client or get_client(), session=session, tools=tools, system=system,
                                            messages=history, state=state, turn=turn, user_text=text, emit=emit)
            except Exception as e:
                category = log_agent_failure(log, e, user_id=user_id, conversation_id=conv.id, turn=turn)
                msg = USER_MESSAGES[category]
                await emit("error", {"message": msg})
                result = {"rows": [{"role": "assistant", "content": [{"type": "text", "text": msg}]}], "text": msg,
                          "trace": [], "usage": {}, "tool_calls": [], "truncated": False}
            await asyncio.to_thread(_save, conv.id, turn, text, result, state, not rows)
            await emit("done", {"conversation_id": conv.id, "usage": result["usage"], "text": result["text"], "language": lang})
        except Exception as e:  # last-resort
            log_agent_failure(log, e, user_id=user_id, stage="stream_chat")
            await emit("error", {"message": USER_MESSAGES["other"]})
        finally:
            await q.put(None)

    task = asyncio.create_task(work())
    try:
        while (ev := await q.get()) is not None:
            yield ev
    finally:
        if not task.done():
            task.cancel()
