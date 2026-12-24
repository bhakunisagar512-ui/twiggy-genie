from contextlib import asynccontextmanager
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

_TOOLS_CACHE: dict[str, list[dict]] = {}


def to_anthropic_tools(tools) -> list[dict]:
    out = [{"name": t.name, "description": (t.description or "").strip(), "input_schema": t.inputSchema} for t in tools]
    if out:
        out[-1]["cache_control"] = {"type": "ephemeral"}
    return out


@asynccontextmanager
async def mcp_session(url: str, token: str):
    """Opens an MCP session to the Twiggy server with the *user's* bearer token."""
    async with streamablehttp_client(url, headers={"Authorization": f"Bearer {token}"}) as (r, w, _):
        async with ClientSession(r, w) as session:
            await session.initialize()
            yield session


async def get_tools(session: ClientSession, url: str) -> list[dict]:
    if url not in _TOOLS_CACHE:  # static definitions: cache across turns
        _TOOLS_CACHE[url] = to_anthropic_tools((await session.list_tools()).tools)
    return _TOOLS_CACHE[url]
