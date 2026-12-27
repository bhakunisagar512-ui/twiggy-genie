"""Token-exposure hardening: the user's bearer token may only ever be sent to this backend itself."""
import asyncio
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.agent.mcp_client import mcp_session
from app.core.config import Settings, get_settings
from app.core.logging import describe_exception, install, redact
from app.core.mcp_url import McpConfigError, validate_mcp_url
from .test_agent import FakeClient, chat, txt

OWN = "https://twiggy-genie-api-tbg4.onrender.com"


def prod(**kw):
    return Settings(_env_file=None, environment="production", render_external_url=OWN, **kw)


# ---------- URL validation ----------
def test_valid_self_hosted_urls_accepted():
    assert validate_mcp_url(OWN + "/mcp", prod())
    assert validate_mcp_url(OWN + "/mcp/", prod())
    assert validate_mcp_url("https://api.example.com/mcp", prod(public_base_url="https://api.example.com"))
    dev = Settings(_env_file=None, environment="development")
    assert validate_mcp_url("http://localhost:8000/mcp", dev) and validate_mcp_url("http://127.0.0.1:9/mcp", dev)


@pytest.mark.parametrize("bad", [
    "https://twiggy-genie-api.onrender.com/mcp",              # the placeholder host that belongs to someone else
    "https://evil.example.com/mcp",
    OWN + ".evil.com/mcp",                                    # look-alike suffix
    "https://evil.com/" + OWN[8:] + "/mcp",
    "https://" + OWN[8:] + "@evil.com/mcp",                   # userinfo trick
    "https://user:pw@" + OWN[8:] + "/mcp",                    # credentials in URL
    OWN + ":8443/mcp",                                        # wrong port
    OWN + "/other", OWN + "/mcp?x=1", OWN + "/mcp#f", "ftp://" + OWN[8:] + "/mcp", "", "not a url", "https:///mcp",
])
def test_wrong_hosts_and_malformed_urls_rejected(bad):
    with pytest.raises(McpConfigError):
        validate_mcp_url(bad, prod())


def test_http_and_loopback_rejected_in_production():
    for u in ("http://" + OWN[8:] + "/mcp", "http://localhost:8000/mcp", "https://localhost/mcp", "http://127.0.0.1:10000/mcp"):
        with pytest.raises(McpConfigError):
            validate_mcp_url(u, prod())


def test_production_without_known_own_origin_fails_closed():
    with pytest.raises(McpConfigError, match="no public backend origin"):
        validate_mcp_url(OWN + "/mcp", Settings(_env_file=None, environment="production"))


def test_non_loopback_foreign_host_rejected_in_dev_too():
    with pytest.raises(McpConfigError):
        validate_mcp_url("https://twiggy-genie-api.onrender.com/mcp", Settings(_env_file=None, environment="development"))


# ---------- redirects ----------
class _Rec(BaseHTTPRequestHandler):
    hits: list = []
    def _h(self):
        type(self).hits.append(dict(self.headers)); self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
    do_GET = do_POST = do_DELETE = _h
    def log_message(self, *a): pass


def _serve(handler):
    srv = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_redirect_never_forwards_authorization_to_another_host():
    class Evil(_Rec): hits = []
    evil = _serve(Evil)

    class Front(BaseHTTPRequestHandler):
        def _r(self):
            self.send_response(307); self.send_header("Location", f"http://127.0.0.1:{evil.server_port}/mcp")
            self.send_header("Content-Length", "0"); self.end_headers()
        do_GET = do_POST = do_DELETE = _r
        def log_message(self, *a): pass
    front = _serve(Front)
    secret = "eyJhbGciOi.FAKEPAYLOADFAKEPAYLOAD.FAKESIG"

    async def go():
        async with mcp_session(f"http://127.0.0.1:{front.server_port}/mcp", secret) as s:
            await s.list_tools()
    with pytest.raises(BaseException) as ei:
        asyncio.run(go())
    evil.shutdown(); front.shutdown()
    assert Evil.hits == [], "redirect target received a request (token could have leaked)"
    errs = describe_exception(ei.value)
    assert any(e.get("status") == 307 for e in errs), errs
    assert secret not in json.dumps(errs)


# ---------- agent refuses to connect to unexpected hosts ----------
def test_stream_chat_refuses_foreign_mcp_host_and_never_connects(server, api, monkeypatch, caplog):
    s = get_settings()
    tok = api.token()
    called = []
    import app.agent.runner as runner
    monkeypatch.setattr(runner, "mcp_session", lambda *a, **k: called.append(a) or (_ for _ in ()).throw(AssertionError("connected!")))
    monkeypatch.setattr(s, "environment", "production")
    monkeypatch.setattr(s, "render_external_url", OWN)
    monkeypatch.setattr(s, "mcp_server_url", "https://twiggy-genie-api.onrender.com/mcp")
    with caplog.at_level(logging.INFO):
        evs, done = chat(server, api, tok, "egg biryani", FakeClient(lambda m: [txt("unreachable")]))
    assert called == [], "agent opened an MCP connection to a disallowed host"
    assert any(e["event"] == "error" for e in evs) and "misconfigured" in done["text"]
    log = caplog.text
    rec = json.loads(next(r.getMessage() for r in caplog.records if r.getMessage().startswith("agent_failure")).split(" ", 1)[1])
    assert rec["category"] == "mcp_config" and rec["errors"][0]["type"] == "McpConfigError"
    assert tok not in log and "Bearer" not in log


def test_stream_chat_works_end_to_end_with_valid_self_url(server, api, monkeypatch):
    monkeypatch.setattr(get_settings(), "mcp_server_url", server + "/mcp")  # loopback, non-production
    from app.agent.runner import stream_chat
    tok = api.token(); uid = api.get(tok, "/api/me").json()["id"]

    async def go():
        return [e async for e in stream_chat(uid, tok, "hello", None, client=FakeClient(lambda m: [txt("hi there")]))]  # url from settings
    evs = asyncio.run(go())
    assert not any(e["event"] == "error" for e in evs) and evs[-1]["data"]["text"] == "hi there"


# ---------- logging hygiene ----------
def test_redaction_patterns():
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcDEFghiJKL"
    samples = [f"token={jwt}", "Authorization: Bearer abc.def-123", "key sk-ant-api03-AAAABBBBCCCC", "{'authorization': 'Bearer xyz123'}",
               "postgresql+psycopg://user:supersecretpw@ep-x.neon.tech/db", "confirmation cf_AbCdEfGhIjKlMnOpQrStUvWx"]
    out = " | ".join(redact(x) for x in samples)
    for leak in (jwt, "abc.def-123", "AAAABBBBCCCC", "xyz123", "supersecretpw", "AbCdEfGhIjKlMnOpQrStUvWx"):
        assert leak not in out, leak
    assert "ep-x.neon.tech" in out  # only the secret is removed


def test_logging_filter_redacts_records_and_tracebacks():
    import io
    install()
    buf = io.StringIO(); h = logging.StreamHandler(buf); h.setFormatter(logging.Formatter("%(message)s"))
    lg = logging.getLogger("twiggy.test_redact"); lg.addHandler(h); lg.setLevel(logging.INFO); lg.propagate = False
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcDEFghiJKL"
    lg.info("calling with %s and headers %s", jwt, {"Authorization": "Bearer plainsecret99"})  # (bare unlabeled secrets cannot be pattern-matched; we never log them)
    try:
        raise RuntimeError(f"upstream said Bearer {jwt}")
    except RuntimeError:
        lg.exception("boom")
    lg.info("dict arg %(h)s", {"h": "Authorization: Bearer plainsecret99"})
    out = buf.getvalue()
    assert jwt not in out and "plainsecret99" not in out and "[JWT]" in out


def test_exception_group_is_unwrapped_and_logged_without_secrets(server, api, caplog):
    tok = api.token(); uid = api.get(tok, "/api/me").json()["id"]
    from app.agent.runner import stream_chat

    async def go():
        return [e async for e in stream_chat(uid, tok, "hi", None, client=FakeClient(lambda m: [txt("x")]), mcp_url="http://127.0.0.1:9/mcp")]
    with caplog.at_level(logging.INFO):
        evs = asyncio.run(go())
    rec = json.loads(next(r.getMessage() for r in caplog.records if r.getMessage().startswith("agent_failure")).split(" ", 1)[1])
    assert rec["category"] == "mcp_connect" and rec["errors"][0]["type"] == "ConnectError" and rec["user_id"] == uid
    assert "couldn't reach" in evs[-1]["data"]["text"].lower()
    assert tok not in caplog.text and "Authorization" not in caplog.text
