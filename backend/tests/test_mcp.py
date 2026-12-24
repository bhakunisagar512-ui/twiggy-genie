import httpx
import pytest
from .helpers import find_dish

TOOLS = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order"}


def test_list_tools_and_schemas(server, api, mcp_call):
    err, tools = mcp_call(api.token(), "__list__")
    assert {t.name for t in tools} == TOOLS
    for t in tools:
        assert t.inputSchema["type"] == "object" and t.outputSchema, t.name
    req = {t.name: set(t.inputSchema.get("required", [])) for t in tools}
    assert req["get_menu"] == {"restaurant_id"} and req["add_to_cart"] == {"dish_id"}
    assert req["place_order"] == {"confirmation_id"} and req["cancel_order"] == {"order_id"}


def test_unauthorized_access(server):
    r = httpx.post(server + "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                   headers={"Accept": "application/json, text/event-stream"})
    assert r.status_code == 401
    r = httpx.post(server + "/mcp", json={}, headers={"Authorization": "Bearer nonsense", "Accept": "application/json, text/event-stream"})
    assert r.status_code == 401


def test_all_tools_flow_with_user_context(api, mcp_call):
    ta, tb = api.token("veg", ["peanuts"], "Bengaluru", 500), api.token("nonveg", [], "Bengaluru", 500)
    err, s = mcp_call(ta, "search_restaurants", {"max_price": 400, "limit": 3})
    assert not err and s["count"] > 0 and s["city"] == "Bengaluru"
    rid = s["restaurants"][0]["id"]
    err, m = mcp_call(ta, "get_menu", {"restaurant_id": rid})
    assert not err and all(d["veg_type"] == "veg" and "peanut" not in d["allergens"] for d in m["dishes"])
    dish = next(d for d in m["dishes"] if d["price"] < 400)["id"]
    err, c = mcp_call(ta, "add_to_cart", {"dish_id": dish})
    assert not err and c["items"][0]["dish_id"] == dish
    assert mcp_call(tb, "view_cart")[1]["items"] == []  # per-user isolation via MCP
    err, c = mcp_call(ta, "view_cart")
    assert c["total"] == c["subtotal"] + c["delivery_fee"]
    err, p = mcp_call(ta, "preview_order")
    assert not err and p["confirmation_id"]
    err, bad = mcp_call(tb, "place_order", {"confirmation_id": p["confirmation_id"]})
    assert err and "INVALID_CONFIRMATION" in bad
    err, o = mcp_call(ta, "place_order", {"confirmation_id": p["confirmation_id"]})
    assert not err and o["status"] == "PLACED"
    err, tr = mcp_call(ta, "track_order", {"order_id": o["order_id"]})
    assert not err and tr["order_id"] == o["order_id"]
    assert mcp_call(tb, "track_order", {"order_id": o["order_id"]})[0] is True
    err, listing = mcp_call(ta, "track_order")
    assert any(x["order_id"] == o["order_id"] for x in listing["recent_orders"])
    err, cx = mcp_call(ta, "cancel_order", {"order_id": o["order_id"]})
    assert not err and cx["status"] == "CANCELLED"


def test_guardrails_apply_through_mcp(api, mcp_call):
    t = api.token("veg", ["dairy"], "Mumbai")
    d, _ = find_dish("Mumbai", lambda d: d.veg_type == "nonveg")
    err, msg = mcp_call(t, "add_to_cart", {"dish_id": d})
    assert err and "DIET" in msg
    d, _ = find_dish("Mumbai", lambda d: "dairy" in (d.allergens or []) and d.veg_type == "veg")
    err, msg = mcp_call(t, "add_to_cart", {"dish_id": d})
    assert err and "ALLERGEN" in msg
    err, msg = mcp_call(t, "place_order", {"confirmation_id": "made-up"})
    assert err and "INVALID_CONFIRMATION" in msg
