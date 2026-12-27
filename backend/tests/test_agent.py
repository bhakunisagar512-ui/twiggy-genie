import asyncio
import json
from types import SimpleNamespace as NS
import httpx
import pytest
from app.agent.gates import gate_tool_call, is_explicit_confirmation
from app.agent.runner import stream_chat, build_messages
from app.models import Message
from .helpers import find_dish, order_count

URL = None


class FakeClient:
    """Scripted stand-in for the Anthropic client: policy(messages) -> list of content blocks."""
    def __init__(self, policy):
        self.policy, self.calls = policy, []
        self.messages = self

    def stream(self, **kw):
        self.calls.append(kw)
        blocks = self.policy(kw["messages"])
        content = [NS(type="text", text=b["text"]) if b["type"] == "text" else NS(type="tool_use", id=b["id"], name=b["name"], input=b["input"]) for b in blocks]
        msg = NS(content=content, usage=NS(input_tokens=10, output_tokens=5, cache_read_input_tokens=0, cache_creation_input_tokens=0))

        class S:
            async def __aenter__(s): return s
            async def __aexit__(s, *a): return False
            @property
            def text_stream(s):
                async def g():
                    for b in blocks:
                        if b["type"] == "text":
                            yield b["text"]
                return g()
            async def get_final_message(s): return msg
        return S()


def tu(name, **args):
    return {"type": "tool_use", "id": f"tu_{name}_{len(json.dumps(args))}", "name": name, "input": args}


def txt(t):
    return {"type": "text", "text": t}


def last_results(messages):
    out = []
    for m in reversed(messages):
        if m["role"] == "user" and isinstance(m["content"], list):
            return [json.loads(b["content"]) if not b.get("is_error") else b["content"] for b in m["content"]]
    return out


def chat(server, api, tok, text, client, conv=None):
    uid = api.get(tok, "/api/me").json()["id"]

    async def go():
        evs = []
        async for ev in stream_chat(uid, tok, text, conv, client=client, mcp_url=server + "/mcp"):
            evs.append(ev)
        return evs
    evs = asyncio.run(go())
    done = next(e for e in evs if e["event"] == "done")["data"]
    return evs, done


def test_gate_unit():
    st = {"previews": {"cf_1": 1}}
    assert gate_tool_call("place_order", {"confirmation_id": "cf_1"}, st, 1, "yes") is not None   # same turn
    assert gate_tool_call("place_order", {"confirmation_id": "cf_x"}, st, 2, "yes") is not None   # unknown id
    assert gate_tool_call("place_order", {"confirmation_id": "cf_1"}, st, 2, "looks good") is not None
    assert gate_tool_call("place_order", {"confirmation_id": "cf_1"}, st, 2, "yes, place it") is None
    assert gate_tool_call("place_order", {"confirmation_id": "cf_1", "acknowledge_high_value": True}, st, 2, "yes") is not None
    st["hv_pending"] = {"cf_1": 2}
    assert gate_tool_call("place_order", {"confirmation_id": "cf_1", "acknowledge_high_value": True}, st, 3, "yes") is None
    for t in ("sounds great", "yes but make it two", "no", "can you place it?", "not yet", "nice choice", "ok", "what's the total?"):
        assert not is_explicit_confirmation(t), t
    for t in ("yes", "Yes, please!", "confirm", "go ahead", "Place the order"):
        assert is_explicit_confirmation(t), t


def test_basic_ordering_multiturn_and_confirmation(server, api):
    tok = api.token("veg", ["peanuts"], "Bengaluru", 500)
    d, rid = find_dish("Bengaluru", lambda d: d.veg_type == "veg" and not d.allergens and d.price < 200)

    def policy(msgs):
        res = last_results(msgs)
        user_text = next(m["content"] for m in reversed(msgs) if m["role"] == "user" and isinstance(m["content"], str))
        n_tool_msgs = sum(1 for m in msgs if m["role"] == "user" and isinstance(m["content"], list))
        if user_text.startswith("order"):
            seq = [tu("search_restaurants", max_price=250), tu("add_to_cart", dish_id=d, budget=500), tu("preview_order")]
            # also tries to place immediately in the same turn: must be gated
            if n_tool_msgs < 3:
                return [seq[n_tool_msgs]]
            if n_tool_msgs == 3:
                return [tu("place_order", confirmation_id=res[0]["confirmation_id"])]
            return [txt("Preview ready. Confirm?")]
        if user_text.startswith("make it two"):
            return [tu("add_to_cart", dish_id=d, quantity=2, set_quantity=True)] if n_tool_msgs == 0 or isinstance(msgs[-1]["content"], str) else [txt("Updated to 2.")]
        if user_text == "looks good":
            cid = next(json.loads(b["content"])["confirmation_id"] for m in msgs if m["role"] == "user" and isinstance(m["content"], list)
                       for b in m["content"] if "confirmation_id" in b["content"])
            return [tu("place_order", confirmation_id=cid)] if isinstance(msgs[-1]["content"], str) else [txt("Please say yes to confirm.")]
        if user_text == "yes":
            if isinstance(msgs[-1]["content"], str):
                return [tu("preview_order")]
            r = last_results(msgs)[0]
            if "confirmation_id" in r and isinstance(r, dict) and "status" not in r:
                return [tu("place_order", confirmation_id=r["confirmation_id"])]
            return [txt("Order placed.")]
        return [txt("?")]

    before = order_count()
    evs, done = chat(server, api, tok, "order something cheap", FakeClient(policy))
    tools = [e["data"]["tool"] for e in evs if e["event"] == "tool_end"]
    assert tools == ["search_restaurants", "add_to_cart", "preview_order", "place_order"]
    gated = [e["data"] for e in evs if e["event"] == "tool_end" and e["data"]["tool"] == "place_order"][0]
    assert not gated["ok"] and "[GATE]" in gated["error"]
    assert order_count() == before                       # nothing placed without confirmation
    assert done["usage"]["llm_calls"] == 5
    conv = done["conversation_id"]
    # multi-turn modification (history is loaded from DB)
    fc = FakeClient(policy)
    evs, _ = chat(server, api, tok, "make it two", fc, conv)
    assert api.get(tok, "/api/cart").json()["items"][0]["quantity"] == 2
    assert any(m["role"] == "user" and m["content"] == "order something cheap" for m in fc.calls[0]["messages"])
    # "looks good" is not a confirmation, and the cart changed so the old preview is dead anyway
    evs, _ = chat(server, api, tok, "looks good", FakeClient(policy), conv)
    assert order_count() == before
    # cart changed after preview -> the model must re-preview; "yes" in a later turn then places
    chat(server, api, tok, "order again", FakeClient(lambda m: [txt("ok?")]), conv)
    api.post(tok, "/api/cart/items", {"dish_id": d, "quantity": 1, "set_quantity": True})

    # preview in one turn
    def p2(msgs):
        return [tu("preview_order")] if isinstance(msgs[-1]["content"], str) else [txt("Here is your preview. Confirm?")]
    chat(server, api, tok, "show me the preview", FakeClient(p2), conv)
    evs, _ = chat(server, api, tok, "yes", FakeClient(lambda m: [tu("place_order", confirmation_id=json.loads(next(b["content"] for mm in m if mm["role"] == "user" and isinstance(mm["content"], list) for b in mm["content"] if "confirmation_id" in b["content"]))["confirmation_id"])] if isinstance(m[-1]["content"], str) else [txt("Placed.")]), conv)
    assert order_count() == before + 1


def test_tool_failure_reported_to_model_not_crash(server, api):
    tok = api.token("veg", [], "Bengaluru")
    meat, _ = find_dish("Bengaluru", lambda d: d.veg_type == "nonveg")

    def policy(msgs):
        if isinstance(msgs[-1]["content"], str):
            return [tu("add_to_cart", dish_id=meat)]
        assert msgs[-1]["content"][0].get("is_error") and "DIET" in msgs[-1]["content"][0]["content"]
        return [txt("Sorry, that dish isn't vegetarian.")]
    evs, done = chat(server, api, tok, "add the chicken", FakeClient(policy))
    assert "isn't vegetarian" in done["text"]
    assert api.get(tok, "/api/cart").json()["items"] == []


def test_unreachable_mcp_is_handled(server, api):
    tok = api.token()
    uid = api.get(tok, "/api/me").json()["id"]

    async def go():
        return [e async for e in stream_chat(uid, tok, "hi", None, client=FakeClient(lambda m: [txt("x")]), mcp_url="http://127.0.0.1:9/mcp")]
    evs = asyncio.run(go())
    assert any(e["event"] == "error" for e in evs) and evs[-1]["event"] == "done"


def test_ambiguous_request_asks_question_without_tools(server, api):
    tok = api.token()
    evs, done = chat(server, api, tok, "something nice", FakeClient(lambda m: [txt("What cuisine or budget do you have in mind?")]))
    assert not [e for e in evs if e["event"] == "tool_start"] and done["text"].endswith("?")


def test_iteration_cap(server, api):
    from app.core.config import get_settings
    s = get_settings(); old = s.agent_max_iterations; s.agent_max_iterations = 3
    try:
        evs, done = chat(server, api, api.token(), "loop", FakeClient(lambda m: [tu("view_cart")]))
        assert done["usage"]["llm_calls"] == 3 and "step limit" in done["text"]
    finally:
        s.agent_max_iterations = old


def test_conversation_isolation(server, api):
    a, b = api.token(), api.token()
    _, d1 = chat(server, api, a, "hi", FakeClient(lambda m: [txt("hello")]))
    _, d2 = chat(server, api, b, "hi", FakeClient(lambda m: [txt("hello")]), d1["conversation_id"])
    assert d2["conversation_id"] != d1["conversation_id"]
    assert api.get(b, f"/api/conversations/{d1['conversation_id']}").status_code == 404


def test_confirmation_id_survives_history_compression(server, api):
    """Regression: after >AGENT_HISTORY_FULL_TURNS turns the preview's tool exchange is collapsed to text;
    the pending confirmation_id must still reach the model (via the per-user context) so 'yes' places the order."""
    import re
    tok = api.token("veg", [], "Bengaluru", 1000)
    d, _ = find_dish("Bengaluru", lambda d: d.veg_type == "veg" and not d.allergens and d.price < 250)
    api.post(tok, "/api/cart/items", {"dish_id": d})
    before = order_count()

    def p_preview(msgs):
        return [tu("preview_order")] if isinstance(msgs[-1]["content"], str) else [txt("Preview above. Confirm?")]
    _, done = chat(server, api, tok, "show preview", FakeClient(p_preview))
    conv = done["conversation_id"]
    for i in range(4):  # push the preview turn out of the full-history window
        chat(server, api, tok, f"just chatting {i}", FakeClient(lambda m: [txt("ok")]), conv)
    seen = {}

    def p_yes(msgs):
        if isinstance(msgs[-1]["content"], str):
            seen["history_has_id"] = "cf_" in json.dumps(msgs)
            sys_txt = " ".join(b["text"] for b in fc.calls[-1]["system"])
            cid = re.search(r"confirmation_id=(cf_[\w-]+)", sys_txt).group(1)
            return [tu("place_order", confirmation_id=cid)]
        return [txt("Placed.")]
    fc = FakeClient(p_yes)
    evs, _ = chat(server, api, tok, "yes, place the order", fc, conv)
    assert seen["history_has_id"] is False          # history really was compressed
    assert order_count() == before + 1              # ...and the order still went through
    # consumed -> no longer advertised as pending
    fc2 = FakeClient(lambda m: [txt("ok")])
    chat(server, api, tok, "thanks", fc2, conv)
    assert "confirmation_id=" not in " ".join(b["text"] for b in fc2.calls[0]["system"])
