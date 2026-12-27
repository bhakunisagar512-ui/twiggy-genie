"""Deepgram voice, mediated by the backend: the permanent DEEPGRAM_API_KEY never leaves the server.

STT: the browser records one utterance and POSTs it to /api/voice/transcribe; we forward it to Deepgram's
pre-recorded endpoint (/v1/listen) which accepts WebM/Opus directly. TTS: /api/voice/speak proxies /v1/speak.
Deepgram currently has NO Hindi TTS voice, so Hindi replies are spoken by the browser's own speech synthesis
(the API reports this via /api/voice/config)."""
import logging
import re
import socket
import ssl
import time
from collections import defaultdict, deque
import httpx
from ..core.config import get_settings
from ..core.errors import DomainError

log = logging.getLogger("twiggy.voice")
TTS_MAX_CHARS = 2000          # Deepgram's per-request limit
_transport: httpx.AsyncBaseTransport | None = None   # tests inject httpx.MockTransport
_hits: dict[str, deque] = defaultdict(deque)


def set_transport(t: httpx.AsyncBaseTransport | None) -> None:
    global _transport
    _transport = t


def configured() -> bool:
    return bool(get_settings().deepgram_api_key)


def config() -> dict:
    return {"stt": configured(), "tts": {"en": configured(), "hi": False},
            "tts_hindi_fallback": "browser", "languages": ["en", "hi"]}


def rate_limit(user_id: str) -> None:
    s = get_settings()
    now, q = time.monotonic(), _hits[user_id]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= s.voice_rate_per_minute:
        raise DomainError("VOICE_RATE_LIMITED", "Too many voice requests; please wait a moment", 429)
    q.append(now)


def _chain(e: BaseException, limit: int = 6) -> list[BaseException]:
    out: list[BaseException] = []
    while e is not None and len(out) < limit and e not in out:
        out.append(e)
        e = e.__cause__ or e.__context__
    return out


def _category(chain: list[BaseException]) -> str:
    """Only reliably identifiable categories; otherwise 'other'."""
    if any(isinstance(x, socket.gaierror) for x in chain):
        return "dns"
    if any(isinstance(x, ssl.SSLError) for x in chain):
        return "tls"
    if any(isinstance(x, (ConnectionError, TimeoutError, OSError)) for x in chain) or any(
            isinstance(x, (httpx.ConnectError, httpx.ConnectTimeout)) for x in chain):
        return "connection"
    if any(isinstance(x, httpx.ProxyError) for x in chain):
        return "proxy"
    if any(isinstance(x, (httpx.ReadError, httpx.WriteError, httpx.RemoteProtocolError, httpx.NetworkError)) for x in chain):
        return "network_io"
    return "other"


def _log_failure(op: str, e: BaseException) -> None:
    """Diagnostics for Render logs: class names only. Never the exception message, headers, bodies, audio or user data
    (messages can embed URLs/hosts; classes cannot)."""
    chain = _chain(e)
    log.warning("deepgram %s failed: class=%s category=%s chain=%s", op, type(e).__name__, _category(chain),
                " <- ".join(f"{type(x).__module__.split('.')[0]}.{type(x).__name__}" for x in chain))
    if any(type(x).__name__ == "LocalProtocolError" for x in chain):   # request could not even be serialised: report key metadata
        log.warning("deepgram %s key metadata (no key material): %s", op, key_diagnostics())


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=5.0), transport=_transport, follow_redirects=False)


def key_diagnostics(key: str | None = None) -> dict:
    """Metadata ONLY about the configured key (never the key or any part of it). `h11_accepts_header` is the
    authoritative check: it asks the HTTP/1.1 library whether the exact Authorization value would be sent."""
    import h11
    k = get_settings().deepgram_api_key if key is None else key
    core = k.strip()
    try:
        h11.Request(method="POST", target="/", headers=[("host", "x"), ("authorization", f"Token {k}")])
        ok = True
    except h11.LocalProtocolError:
        ok = False
    return {"present": bool(k), "length": len(k), "leading_whitespace": k[:1].isspace(), "trailing_whitespace": k[-1:].isspace(),
            "cr_or_lf": "\r" in k or "\n" in k, "whitespace_only": bool(k) and not core,
            "inner_whitespace": any(ch.isspace() for ch in core), "surrounding_quotes": len(core) >= 2 and core[0] in "\"'" and core[-1] == core[0],
            "non_ascii": not k.isascii(), "h11_accepts_header": ok}


def log_key_diagnostics() -> None:
    """Startup: warn (metadata only) when a configured key could not be sent as an HTTP header."""
    d = key_diagnostics()
    if d["present"] and (not d["h11_accepts_header"] or d["surrounding_quotes"] or d["non_ascii"] or d["inner_whitespace"] or d["cr_or_lf"]):
        log.warning("DEEPGRAM_API_KEY looks malformed (metadata only): %s", d)


def _headers() -> dict:
    return {"Authorization": f"Token {get_settings().deepgram_api_key}"}


def _provider_error(resp: httpx.Response) -> DomainError:
    # Never echo the provider body/headers (could contain account details); map to our own codes.
    if resp.status_code in (401, 403):
        return DomainError("VOICE_PROVIDER_AUTH", "Voice service credentials were rejected by the provider", 502)
    if resp.status_code == 402:
        return DomainError("VOICE_PROVIDER_QUOTA", "Voice service quota exhausted", 502)
    if resp.status_code == 413:
        return DomainError("VOICE_TOO_LONG", "Audio or text too long for the voice service", 413)
    if resp.status_code == 429:
        return DomainError("VOICE_PROVIDER_BUSY", "Voice service is busy; try again shortly", 503)
    return DomainError("VOICE_PROVIDER_ERROR", f"Voice service error ({resp.status_code})", 502)


def stt_language(pref: str) -> str:
    """Deepgram language for a user preference: nova-3 'multi' handles Hindi/English code-switching."""
    return {"en": "en", "hi": "hi"}.get(pref, "multi")


async def transcribe(audio: bytes, content_type: str, pref_language: str) -> dict:
    s = get_settings()
    if not configured():
        raise DomainError("VOICE_NOT_CONFIGURED", "Voice is not configured on this server", 503)
    if not audio:
        raise DomainError("EMPTY_AUDIO", "No audio received", 400)
    if len(audio) > s.voice_max_audio_bytes:
        raise DomainError("VOICE_TOO_LONG", "Audio too long; keep each utterance under ~60 seconds", 413)
    params = {"model": s.deepgram_stt_model, "language": stt_language(pref_language), "smart_format": "true", "punctuate": "true"}
    try:
        async with _client() as c:
            r = await c.post(s.deepgram_base_url + "/v1/listen", params=params, content=audio,
                             headers={**_headers(), "Content-Type": content_type or "application/octet-stream"})
    except httpx.TimeoutException as e:
        _log_failure("stt", e)
        raise DomainError("VOICE_TIMEOUT", "Voice service timed out", 504)
    except httpx.HTTPError as e:
        _log_failure("stt", e)
        raise DomainError("VOICE_UNREACHABLE", "Could not reach the voice service", 502)
    if r.status_code != 200:
        raise _provider_error(r)
    try:
        alt = r.json()["results"]["channels"][0]["alternatives"][0]
    except (ValueError, KeyError, IndexError, TypeError):
        raise DomainError("VOICE_PROVIDER_ERROR", "Unexpected response from the voice service", 502)
    return {"transcript": (alt.get("transcript") or "").strip(), "confidence": alt.get("confidence"),
            "language": params["language"]}


_MD = re.compile(r"[*_`#>|~]+")
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\u2705]")


def clean_for_speech(text: str) -> str:
    """Markdown/bullets/emoji out, '₹250' -> '250 rupees', trimmed to the provider limit at a sentence edge."""
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text or "")
    t = re.sub(r"₹\s?(\d[\d,]*(?:\.\d+)?)", r"\1 rupees", t)
    t = re.sub(r"(?m)^\s*[-•*]\s+", "", t)
    t = _EMOJI.sub("", _MD.sub("", t))
    t = re.sub(r"\s*\n+\s*", ". ", t)
    t = re.sub(r"\.\s*\.", ".", re.sub(r"\s+", " ", t)).strip()
    if len(t) > TTS_MAX_CHARS:
        cut = t[:TTS_MAX_CHARS]
        i = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
        t = cut[: i + 1] if i > 200 else cut
    return t


async def speak(text: str, language: str) -> tuple[bytes, str]:
    s = get_settings()
    if language == "hi":
        raise DomainError("TTS_LANGUAGE_UNSUPPORTED", "Deepgram has no Hindi voice; use the browser's speech synthesis", 422)
    if not configured():
        raise DomainError("VOICE_NOT_CONFIGURED", "Voice is not configured on this server", 503)
    t = clean_for_speech(text)
    if not t:
        raise DomainError("EMPTY_TEXT", "Nothing to speak", 400)
    try:
        async with _client() as c:
            r = await c.post(s.deepgram_base_url + "/v1/speak", params={"model": s.deepgram_tts_model, "encoding": "mp3"},
                             json={"text": t}, headers=_headers())
    except httpx.TimeoutException as e:
        _log_failure("tts", e)
        raise DomainError("VOICE_TIMEOUT", "Voice service timed out", 504)
    except httpx.HTTPError as e:
        _log_failure("tts", e)
        raise DomainError("VOICE_UNREACHABLE", "Could not reach the voice service", 502)
    if r.status_code != 200:
        raise _provider_error(r)
    return r.content, "audio/mpeg"
