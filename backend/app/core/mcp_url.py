"""The Genie agent forwards the *user's* bearer token to MCP_SERVER_URL. That URL must therefore be this backend itself."""
from urllib.parse import urlsplit
from .config import Settings, get_settings

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class McpConfigError(Exception):
    """MCP_SERVER_URL is unsafe or misconfigured. The message never contains secrets."""


def _origin(url: str) -> tuple[str, str, int | None]:
    p = urlsplit(url)
    host = (p.hostname or "").lower()
    port = p.port or {"https": 443, "http": 80}.get(p.scheme)
    return p.scheme, host, port


def validate_mcp_url(url: str, s: Settings | None = None) -> str:
    """Return the URL if it is safe to send a bearer token to, else raise McpConfigError.
    production : https only, and scheme+host+port must equal this backend's own public origin
                 (PUBLIC_BASE_URL, or RENDER_EXTERNAL_URL which Render sets automatically).
    otherwise  : additionally http(s) loopback is allowed (local dev / tests)."""
    s = s or get_settings()
    prod = s.environment == "production"
    try:
        p = urlsplit(url or "")
        host, port = (p.hostname or "").lower(), p.port
    except ValueError:
        raise McpConfigError("MCP_SERVER_URL is not a valid URL")
    if p.scheme not in ("http", "https") or not host:
        raise McpConfigError("MCP_SERVER_URL must be an absolute http(s) URL")
    if p.username or p.password:
        raise McpConfigError("MCP_SERVER_URL must not contain credentials")
    if p.query or p.fragment or p.path.rstrip("/") != "/mcp":
        raise McpConfigError("MCP_SERVER_URL must point exactly at <origin>/mcp")
    if prod and p.scheme != "https":
        raise McpConfigError("MCP_SERVER_URL must use https in production")
    origin = _origin(url)
    own = {_origin(u) for u in (s.public_base_url, s.render_external_url) if u}
    if origin in own:
        return url
    if not prod and host in LOOPBACK:
        return url
    if prod and not own:
        raise McpConfigError("no public backend origin known: set PUBLIC_BASE_URL (Render sets RENDER_EXTERNAL_URL itself)")
    raise McpConfigError(f"MCP_SERVER_URL host '{host}' is not this backend's own origin; refusing to send credentials there")
