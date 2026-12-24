import os
import socket
import tempfile
import threading
import time
from pathlib import Path

_tmp = Path(tempfile.mkdtemp()) / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.as_posix()}"
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET_KEY"] = "test-secret-key-test-secret-key-123"
os.environ["SIM_STEP_SECONDS"] = "60"
os.environ["SIM_ENABLED"] = "false"
os.environ["BCRYPT_ROUNDS"] = "4"

import httpx
import pytest
import uvicorn

from scripts.seed import seed


@pytest.fixture(scope="session")
def server():
    seed(os.environ["DATABASE_URL"])
    from app.main import app
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(base + "/api/health").status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    yield base
    srv.should_exit = True
    th.join(5)


@pytest.fixture()
def api(server):
    class Api:
        base = server

        def token(self, diet="veg", allergens=(), city="Bengaluru", budget=None):
            r = httpx.post(server + "/api/eval/token", json={"diet": diet, "allergens": list(allergens), "city": city, "budget": budget})
            assert r.status_code == 200, r.text
            return r.json()["token"]

        def h(self, tok):
            return {"Authorization": f"Bearer {tok}"}

        def get(self, tok, path, **kw):
            return httpx.get(server + path, headers=self.h(tok), **kw)

        def post(self, tok, path, json=None):
            return httpx.post(server + path, headers=self.h(tok), json=json)

    return Api()


@pytest.fixture()
def mcp_call(server):
    """Call an MCP tool over real Streamable HTTP. Returns (is_error, structured_or_text)."""
    import asyncio
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    def call(token, tool, args=None):
        async def go():
            async with streamablehttp_client(server + "/mcp", headers={"Authorization": f"Bearer {token}"}) as (r, w, _):
                async with ClientSession(r, w) as s:
                    await s.initialize()
                    if tool == "__list__":
                        return False, (await s.list_tools()).tools
                    res = await s.call_tool(tool, args or {})
                    if res.isError:
                        return True, "".join(c.text for c in res.content)
                    return False, res.structuredContent
        return asyncio.run(go())
    return call
