"""Controlled agent loop: Claude <-> MCP tools, with code-level gates, iteration cap and usage accounting."""
import json
import time
from typing import Awaitable, Callable
from ..core.config import get_settings
from .gates import gate_tool_call

Emit = Callable[[str, dict], Awaitable[None]]

_START = {"search_restaurants": "Searching restaurants…", "get_menu": "Checking menu…", "add_to_cart": "Adding to cart…",
          "view_cart": "Reading cart…", "preview_order": "Generating order preview…", "place_order": "Placing order…",
          "track_order": "Checking order status…", "cancel_order": "Cancelling order…"}


def _summary(name: str, data, err: str | None) -> str:
    if err:
        return f"Blocked: {err[:160]}"
    d = data if isinstance(data, dict) else {}
    if name == "search_restaurants":
        return f"Found {d.get('count', 0)} restaurants"
    if name == "get_menu":
        return f"{d.get('matching', 0)} matching dishes ({d.get('hidden_unsafe_for_profile', 0)} hidden as unsafe for your profile)"
    if name in ("add_to_cart", "view_cart"):
        return f"Cart: {len(d.get('items', []))} items, total ₹{d.get('total', 0)}"
    if name == "preview_order":
        return f"Preview ready: ₹{d.get('total')} — awaiting your confirmation"
    if name == "place_order":
        return f"Order {d.get('order_id')} placed ({d.get('status')})"
    if name == "cancel_order":
        return f"Order {d.get('order_id')} {d.get('status')}"
    if name == "track_order":
        r = d.get("result") if "result" in d else data
        return f"{len(r) if isinstance(r, list) else 1} order(s)"
    return "done"


def _blocks(content) -> list[dict]:
    out = []
    for b in content:
        if b.type == "text":
            out.append({"type": "text", "text": b.text})
        elif b.type == "tool_use":
            out.append({"type": "tool_use", "id": b.id, "name": b.name, "input": b.input})
    return out


async def run_turn(*, client, session, tools, system, messages: list[dict], state: dict, turn: int, user_text: str,
                   emit: Emit) -> dict:
    s = get_settings()
    new_rows: list[dict] = []   # {role, content}
    trace: list[dict] = []
    usage = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "llm_calls": 0}
    tool_calls: list[dict] = []
    final_text = ""
    for _ in range(s.agent_max_iterations):
        async with client.messages.stream(model=s.anthropic_model, max_tokens=s.agent_max_tokens, system=system,
                                          tools=tools, messages=messages + new_rows) as stream:
            async for t in stream.text_stream:
                await emit("text", {"delta": t})
            msg = await stream.get_final_message()
        u = msg.usage
        usage["llm_calls"] += 1
        usage["input"] += u.input_tokens or 0
        usage["output"] += u.output_tokens or 0
        usage["cache_read"] += getattr(u, "cache_read_input_tokens", 0) or 0
        usage["cache_write"] += getattr(u, "cache_creation_input_tokens", 0) or 0
        blocks = _blocks(msg.content)
        new_rows.append({"role": "assistant", "content": blocks})
        uses = [b for b in blocks if b["type"] == "tool_use"]
        final_text = "".join(b["text"] for b in blocks if b["type"] == "text")
        if not uses:
            return {"rows": new_rows, "text": final_text, "trace": trace, "usage": usage, "tool_calls": tool_calls, "truncated": False}
        results = []
        for tu in uses:
            name, args = tu["name"], tu["input"] or {}
            ev = {"id": tu["id"], "tool": name, "args": args, "label": _START.get(name, name)}
            await emit("tool_start", ev)
            t0 = time.perf_counter()
            err, data, text = gate_tool_call(name, args, state, turn, user_text), None, ""
            if err is None:
                try:
                    res = await session.call_tool(name, args)
                    text = "".join(getattr(c, "text", "") for c in res.content)
                    if res.isError:
                        err = text or "tool error"
                    else:
                        data = res.structuredContent if res.structuredContent is not None else (json.loads(text) if text else None)
                except Exception as e:  # transport/protocol failure: report to the model, never crash the turn
                    err = f"[TOOL_FAILURE] {type(e).__name__}: {e}"
            ms = int((time.perf_counter() - t0) * 1000)
            _track_state(name, args, data, err, state, turn)
            summ = _summary(name, data, err)
            rec = {"id": tu["id"], "tool": name, "args": args, "ok": err is None, "summary": summ, "ms": ms,
                   "error": err, "data": data if err is None else None}
            trace.append(rec)
            tool_calls.append({"tool": name, "args": args, "ok": err is None, "error": err, "data": data})
            await emit("tool_end", rec)
            payload = err if err is not None else json.dumps(data, separators=(",", ":"), ensure_ascii=False)
            results.append({"type": "tool_result", "tool_use_id": tu["id"], "content": payload, **({"is_error": True} if err else {})})
        new_rows.append({"role": "user", "content": results})
    final_text = final_text or "I reached my step limit for this request. Please tell me what to adjust."
    new_rows.append({"role": "assistant", "content": [{"type": "text", "text": final_text}]})
    await emit("text", {"delta": final_text})
    return {"rows": new_rows, "text": final_text, "trace": trace, "usage": usage, "tool_calls": tool_calls, "truncated": True}


def _track_state(name, args, data, err, state, turn):
    if name == "preview_order" and err is None and isinstance(data, dict) and data.get("confirmation_id"):
        state.setdefault("previews", {})[data["confirmation_id"]] = turn
    if name == "place_order" and err is None:
        state.setdefault("previews", {}).pop(args.get("confirmation_id"), None)  # consumed: no longer pending
    if name == "place_order" and err and "HIGH_VALUE_ACK_REQUIRED" in err and args.get("confirmation_id"):
        state.setdefault("hv_pending", {})[args["confirmation_id"]] = turn
