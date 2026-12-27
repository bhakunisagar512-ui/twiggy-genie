"""Log hygiene: redact credentials from every log record/traceback, and describe nested exceptions safely."""
import json
import logging
import re

import httpx

_PATTERNS = [
    (re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"), "[JWT]"),
    (re.compile(r"sk-ant-[A-Za-z0-9_-]+"), "[API_KEY]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer [REDACTED]"),
    (re.compile(r"(?i)(authorization['\"]?\s*[:=]\s*['\"]?)[^\s,'\"}]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(postgres(?:ql)?(?:\+\w+)?://[^:/\s]+:)[^@\s]+@"), r"\1[REDACTED]@"),
    (re.compile(r"\bcf_[A-Za-z0-9_-]{16,}"), "cf_[REDACTED]"),
]


def redact(text: str) -> str:
    for rx, rep in _PATTERNS:
        text = rx.sub(rep, text)
    return text


def install() -> None:
    """Idempotent. Redacts the *final formatted text* (message, args of any type, tracebacks) of every record, for all
    loggers and handlers. Pattern-based: it catches JWTs, API keys, 'Bearer …', Authorization values, DB passwords and
    confirmation ids; our code additionally never passes raw tokens/headers to a logger."""
    if getattr(logging, "_twiggy_redaction", False):
        return
    orig = logging.Formatter.format
    logging.Formatter.format = lambda self, record: redact(orig(self, record))  # type: ignore[assignment]
    if not logging.getLogger().handlers:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging._twiggy_redaction = True  # type: ignore[attr-defined]


def describe_exception(e: BaseException, depth: int = 0) -> list[dict]:
    """Flatten (nested) ExceptionGroups into [{type, message, status?, host?}] — no headers, no tracebacks."""
    if isinstance(e, BaseExceptionGroup) and depth < 5:
        return [d for sub in e.exceptions for d in describe_exception(sub, depth + 1)]
    d: dict = {"type": type(e).__name__, "module": type(e).__module__.split(".")[0], "message": redact(str(e))[:300]}
    if isinstance(e, httpx.HTTPStatusError):
        d["status"] = e.response.status_code
        d["host"] = e.request.url.host
    elif isinstance(e, httpx.RequestError):
        try:
            d["host"] = e.request.url.host
        except RuntimeError:
            pass
    return [d]


def classify(errors: list[dict]) -> str:
    from .mcp_url import McpConfigError
    if any(x["type"] == McpConfigError.__name__ for x in errors):
        return "mcp_config"
    if any(x["module"] == "anthropic" for x in errors):
        return "anthropic"
    if any(x["module"] in ("httpx", "httpcore", "mcp", "anyio") or x["type"].startswith("Connect") for x in errors):
        return "mcp_connect"
    return "other"


USER_MESSAGES = {
    "mcp_config": "The ordering service is misconfigured. Please contact support.",
    "anthropic": "The AI service is temporarily unavailable. Please try again in a moment.",
    "mcp_connect": "I couldn't reach the ordering service. Please try again.",
    "other": "Something went wrong while handling that request. Please try again.",
}


def log_agent_failure(log: logging.Logger, e: BaseException, **ctx) -> str:
    errors = describe_exception(e)
    category = classify(errors)
    log.error("agent_failure %s", json.dumps({"category": category, **ctx, "errors": errors}, default=str))
    return category
