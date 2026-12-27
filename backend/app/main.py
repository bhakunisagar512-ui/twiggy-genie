import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from .api.routes import router
from .core.config import get_settings
from .core.db import SessionLocal
from .core.errors import DomainError
from .core.logging import install as install_logging
from .core.mcp_url import McpConfigError, validate_mcp_url
from .mcp.server import bearer_from_headers, mcp
from .services import auth
from .simulator import run_simulator

install_logging()
log = logging.getLogger("twiggy")
_mcp_asgi = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    for p in s.validate_startup():
        log.error("CONFIG PROBLEM: %s", p)
        if s.environment == "production":
            raise RuntimeError(p)
    try:
        validate_mcp_url(s.mcp_server_url, s)
    except McpConfigError as e:  # do not crash REST/MCP; Genie chat refuses to run until fixed
        log.error("MCP_SERVER_URL rejected, Genie chat disabled: %s", e)
    if s.environment == "production" and not s.anthropic_api_key:
        log.warning("ANTHROPIC_API_KEY not set: Genie chat disabled, MCP/REST still work")
    from .services import voice as _voice
    _voice.log_key_diagnostics()
    sim = asyncio.create_task(run_simulator()) if s.sim_enabled else None
    async with mcp.session_manager.run():
        yield
    if sim:
        sim.cancel()


app = FastAPI(title="Twiggy Genie", version="1.0", lifespan=lifespan)
app.include_router(router)


@app.exception_handler(DomainError)
async def domain_error(_: Request, e: DomainError):
    return JSONResponse({"error": {"code": e.code, "message": e.message}}, status_code=e.status)


class MCPGate:
    """Serves the MCP Streamable-HTTP app at /mcp, rejecting requests without a valid bearer token."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and (scope["path"] == "/mcp" or scope["path"].startswith("/mcp/")):
            if scope["method"] == "OPTIONS":
                return await self.app(scope, receive, send)  # CORS preflight handled by CORSMiddleware
            from starlette.datastructures import Headers
            token = bearer_from_headers(Headers(scope=scope))
            err = None
            if not token:
                err = ("UNAUTHORIZED", "Missing bearer token")
            else:
                with SessionLocal() as db:
                    try:
                        auth.user_from_token(db, token)
                    except DomainError as e:
                        err = (e.code, e.message)
            if err:
                resp = JSONResponse({"error": {"code": err[0], "message": err[1]}}, status_code=401,
                                    headers={"WWW-Authenticate": 'Bearer realm="twiggy"'})
                return await resp(scope, receive, send)
            scope = dict(scope, path="/", raw_path=b"/")
            return await _mcp_asgi(scope, receive, send)
        return await self.app(scope, receive, send)


app.add_middleware(MCPGate)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
                   expose_headers=["Mcp-Session-Id"], allow_credentials=False)
