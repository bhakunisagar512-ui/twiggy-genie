"""Deepgram voice endpoints. The provider is replaced by httpx.MockTransport: no network, no cost, no real key."""
import json
import httpx
import pytest
from app.core.config import get_settings
from app.services import voice

KEY = "dg_test_key_SHOULD_NEVER_LEAK_0123456789"


@pytest.fixture()
def dg(monkeypatch):
    """Configure a fake key and capture every request the backend sends to 'Deepgram'."""
    monkeypatch.setattr(get_settings(), "deepgram_api_key", KEY)
    box = {"requests": [], "handler": None}

    def handler(req: httpx.Request):
        box["requests"].append(req)
        return box["handler"](req)
    voice.set_transport(httpx.MockTransport(handler))
    voice._hits.clear()
    yield box
    voice.set_transport(None)
    voice._hits.clear()


def ok_stt(text="two paneer tikka please", conf=0.97):
    return lambda req: httpx.Response(200, json={"results": {"channels": [{"alternatives": [{"transcript": text, "confidence": conf}]}]}})


def post_audio(api, tok, data=b"\x1aE\xdf\xa3fake-webm", ctype="audio/webm;codecs=opus", **params):
    return httpx.post(api.base + "/api/voice/transcribe", params=params, content=data,
                      headers={**api.h(tok), "Content-Type": ctype})


# ---- auth ----
def test_voice_endpoints_require_auth(server):
    assert httpx.get(server + "/api/voice/config").status_code == 401
    assert httpx.post(server + "/api/voice/transcribe", content=b"x").status_code == 401
    assert httpx.post(server + "/api/voice/speak", json={"text": "hi"}).status_code == 401


def test_not_configured_returns_503_without_calling_provider(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "deepgram_api_key", "")
    tok = api.token()
    assert api.get(tok, "/api/voice/config").json()["stt"] is False
    r = post_audio(api, tok)
    assert r.status_code == 503 and r.json()["error"]["code"] == "VOICE_NOT_CONFIGURED"
    r = api.post(tok, "/api/voice/speak", {"text": "hello"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "VOICE_NOT_CONFIGURED"


def test_config_reports_hindi_tts_unsupported(api, dg):
    c = api.get(api.token(), "/api/voice/config").json()
    assert c["stt"] is True and c["tts"] == {"en": True, "hi": False} and c["tts_hindi_fallback"] == "browser"
    assert KEY not in json.dumps(c)


# ---- STT ----
def test_transcribe_forwards_audio_with_server_side_key_only(api, dg):
    dg["handler"] = ok_stt()
    tok = api.token()
    r = post_audio(api, tok, language="en")
    assert r.status_code == 200
    assert r.json() == {"transcript": "two paneer tikka please", "confidence": 0.97, "language": "en"}
    req = dg["requests"][0]
    assert req.url.path == "/v1/listen" and req.headers["authorization"] == f"Token {KEY}"
    assert req.headers["content-type"].startswith("audio/webm")
    assert req.url.params["model"] == "nova-3" and req.url.params["language"] == "en" and req.content.startswith(b"\x1aE")
    # the key is never reflected to the browser
    assert KEY not in r.text and KEY not in json.dumps(dict(r.headers))


@pytest.mark.parametrize("pref,expected", [("hi", "hi"), ("en", "en"), ("auto", "multi")])
def test_transcribe_language_follows_preference(api, dg, pref, expected):
    dg["handler"] = ok_stt("हाँ ऑर्डर कर दो" if pref == "hi" else "yes")
    tok = api.token()
    httpx.patch(api.base + "/api/me", headers=api.h(tok), json={"language": pref})
    r = post_audio(api, tok)                                  # no query param: user's saved preference is used
    assert r.status_code == 200 and dg["requests"][-1].url.params["language"] == expected and r.json()["language"] == expected


def test_transcribe_hindi_text_round_trips_unicode(api, dg):
    dg["handler"] = ok_stt("मुझे पनीर बटर मसाला चाहिए")
    r = post_audio(api, api.token(), language="hi")
    assert r.json()["transcript"] == "मुझे पनीर बटर मसाला चाहिए"


def test_transcribe_empty_and_oversized_audio(api, dg, monkeypatch):
    dg["handler"] = ok_stt()
    tok = api.token()
    r = post_audio(api, tok, data=b"")
    assert r.status_code == 400 and r.json()["error"]["code"] == "EMPTY_AUDIO"
    monkeypatch.setattr(get_settings(), "voice_max_audio_bytes", 10)
    r = post_audio(api, tok, data=b"x" * 11)
    assert r.status_code == 413 and r.json()["error"]["code"] == "VOICE_TOO_LONG"
    assert dg["requests"] == []                                # neither reached the provider


def test_transcribe_silence_returns_empty_transcript(api, dg):
    dg["handler"] = ok_stt("", 0.0)
    r = post_audio(api, api.token())
    assert r.status_code == 200 and r.json()["transcript"] == ""


@pytest.mark.parametrize("status,code,http", [(401, "VOICE_PROVIDER_AUTH", 502), (403, "VOICE_PROVIDER_AUTH", 502),
                                              (402, "VOICE_PROVIDER_QUOTA", 502), (429, "VOICE_PROVIDER_BUSY", 503),
                                              (500, "VOICE_PROVIDER_ERROR", 502), (413, "VOICE_TOO_LONG", 413)])
def test_provider_errors_are_mapped_and_do_not_leak(api, dg, status, code, http):
    dg["handler"] = lambda req: httpx.Response(status, json={"err_msg": f"secret detail {KEY}", "request_id": "abc"})
    r = post_audio(api, api.token())
    assert r.status_code == http and r.json()["error"]["code"] == code
    assert KEY not in r.text and "secret detail" not in r.text


def test_provider_timeout_and_connection_failure(api, dg):
    def boom(req): raise httpx.ReadTimeout("slow", request=req)
    dg["handler"] = boom
    tok = api.token()
    r = post_audio(api, tok)
    assert r.status_code == 504 and r.json()["error"]["code"] == "VOICE_TIMEOUT"
    def down(req): raise httpx.ConnectError("no route", request=req)
    dg["handler"] = down
    r = post_audio(api, tok)
    assert r.status_code == 502 and r.json()["error"]["code"] == "VOICE_UNREACHABLE"


def test_provider_garbage_response(api, dg):
    dg["handler"] = lambda req: httpx.Response(200, json={"unexpected": True})
    r = post_audio(api, api.token())
    assert r.status_code == 502 and r.json()["error"]["code"] == "VOICE_PROVIDER_ERROR"


# ---- TTS ----
def test_speak_english_returns_audio_and_hides_key(api, dg):
    dg["handler"] = lambda req: httpx.Response(200, content=b"ID3fake-mp3", headers={"content-type": "audio/mpeg"})
    tok = api.token()
    r = api.post(tok, "/api/voice/speak", {"text": "**Your order** is ₹250.\n- Paneer tikka 🎉", "language": "en"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and r.content == b"ID3fake-mp3"
    req = dg["requests"][0]
    sent = json.loads(req.content)["text"]
    assert req.url.path == "/v1/speak" and req.headers["authorization"] == f"Token {KEY}"
    assert req.url.params["model"] == "aura-2-thalia-en"
    assert "250 rupees" in sent and "*" not in sent and "🎉" not in sent and "₹" not in sent
    assert KEY.encode() not in r.content and KEY not in json.dumps(dict(r.headers))


def test_speak_hindi_is_unsupported_by_deepgram(api, dg):
    tok = api.token()
    r = api.post(tok, "/api/voice/speak", {"text": "आपका ऑर्डर तैयार है", "language": "hi"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "TTS_LANGUAGE_UNSUPPORTED"
    httpx.patch(api.base + "/api/me", headers=api.h(tok), json={"language": "hi"})
    assert api.post(tok, "/api/voice/speak", {"text": "hello"}).status_code == 422     # saved preference applies
    assert dg["requests"] == []


def test_speak_validation_and_provider_failure(api, dg):
    tok = api.token()
    assert api.post(tok, "/api/voice/speak", {"text": ""}).status_code == 422
    assert api.post(tok, "/api/voice/speak", {"text": "x" * 6001}).status_code == 422
    assert api.post(tok, "/api/voice/speak", {"text": "***", "language": "en"}).json()["error"]["code"] == "EMPTY_TEXT"
    dg["handler"] = lambda req: httpx.Response(401, json={"x": KEY})
    r = api.post(tok, "/api/voice/speak", {"text": "hello", "language": "en"})
    assert r.status_code == 502 and KEY not in r.text


def test_clean_for_speech_limits_length_at_sentence_edge():
    long = ("This is a sentence about biryani. " * 120)
    out = voice.clean_for_speech(long)
    assert len(out) <= voice.TTS_MAX_CHARS and out.endswith(".")
    assert voice.clean_for_speech("Total: ₹1,250 (incl. ₹25 delivery)") == "Total: 1,250 rupees (incl. 25 rupees delivery)"


def test_voice_rate_limit(api, dg, monkeypatch):
    monkeypatch.setattr(get_settings(), "voice_rate_per_minute", 3)
    dg["handler"] = ok_stt()
    tok = api.token()
    codes = [post_audio(api, tok).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]
    other = api.token()                                           # limit is per user
    assert post_audio(api, other).status_code == 200


def test_voice_transcript_uses_same_chat_pipeline(api, dg, server):
    """A transcript is just text: it goes through the normal agent/gates, so spoken 'yes' cannot skip the preview."""
    from app.agent.gates import gate_tool_call, is_explicit_confirmation
    assert is_explicit_confirmation("Yes, place the order.")                    # typical STT punctuation/casing
    assert is_explicit_confirmation("हाँ, ऑर्डर कर दो।")
    st = {"previews": {"cf_1": 4}}
    assert gate_tool_call("place_order", {"confirmation_id": "cf_1"}, st, 4, "yes place the order") is not None  # same turn


# ---- diagnostic logging: class names only, never messages/keys/bodies/audio ----
SECRET_MSG = "https://api.deepgram.com/v1/listen?token=" + KEY


def _boom(exc):
    def h(req):
        raise exc
    return h


@pytest.mark.parametrize("inner,category", [
    (__import__("socket").gaierror(-2, SECRET_MSG), "dns"),
    (__import__("ssl").SSLCertVerificationError(1, SECRET_MSG), "tls"),
    (ConnectionRefusedError(111, SECRET_MSG), "connection"),
    (RuntimeError(SECRET_MSG), "connection"),   # bare ConnectError with an unrecognised cause: still a connection failure
])
def test_unreachable_logs_class_chain_and_category_only(api, dg, caplog, inner, category):
    import logging
    def h(req):
        err = httpx.ConnectError(SECRET_MSG, request=req)
        err.__cause__ = inner
        raise err
    dg["handler"] = h
    caplog.set_level(logging.WARNING, logger="twiggy.voice")
    r = post_audio(api, api.token(), data=b"AUDIO-BYTES-SECRET" * 20)
    assert r.status_code == 502 and r.json() == {"error": {"code": "VOICE_UNREACHABLE", "message": "Could not reach the voice service"}}
    recs = [x for x in caplog.records if x.name == "twiggy.voice"]
    assert len(recs) == 1
    line = recs[0].getMessage()
    assert "deepgram stt failed" in line and "class=ConnectError" in line and f"category={category}" in line
    assert "httpx.ConnectError <- " in line and type(inner).__name__ in line
    for bad in (KEY, SECRET_MSG, "api.deepgram.com", "token=", "AUDIO-BYTES", "Authorization", "Bearer"):
        assert bad not in line and bad not in str(recs[0].args)
    assert recs[0].exc_info is None                                   # no traceback (tracebacks embed messages)


def test_tts_failure_logs_too_and_status_codes_unchanged(api, dg, caplog):
    import logging
    caplog.set_level(logging.WARNING, logger="twiggy.voice")
    dg["handler"] = _boom(httpx.ReadError(SECRET_MSG))
    tok = api.token()
    r = api.post(tok, "/api/voice/speak", {"text": "private user sentence", "language": "en"})
    assert r.status_code == 502 and r.json()["error"]["code"] == "VOICE_UNREACHABLE"
    dg["handler"] = _boom(httpx.ReadTimeout(SECRET_MSG))
    r = api.post(tok, "/api/voice/speak", {"text": "private user sentence", "language": "en"})
    assert r.status_code == 504 and r.json()["error"]["code"] == "VOICE_TIMEOUT"
    lines = [x.getMessage() for x in caplog.records if x.name == "twiggy.voice"]
    assert len(lines) == 2 and "deepgram tts failed" in lines[0] and "category=network_io" in lines[0] and "class=ReadTimeout" in lines[1]
    assert not any("private user sentence" in l or KEY in l or SECRET_MSG in l for l in lines)


def test_provider_http_errors_and_success_do_not_log_failures(api, dg, caplog):
    import logging
    caplog.set_level(logging.WARNING, logger="twiggy.voice")
    tok = api.token()
    dg["handler"] = ok_stt()
    assert post_audio(api, tok).status_code == 200
    dg["handler"] = lambda req: httpx.Response(401, json={"x": KEY})
    assert post_audio(api, tok).status_code == 502
    assert not [x for x in caplog.records if x.name == "twiggy.voice"]


# ---- real HTTP stack (h11) regression: a MockTransport never serialises headers, so it cannot show this class of bug ----
import http.server
import threading


@pytest.fixture()
def local_deepgram(monkeypatch):
    """A real HTTP server standing in for Deepgram, used with the real httpx/httpcore/h11 stack."""
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("content-length", 0)))
            seen.append(self.headers.get("authorization"))
            if self.path.startswith("/v1/speak"):
                body, ctype = b"ID3fake", "audio/mpeg"
            else:
                body, ctype = json.dumps({"results": {"channels": [{"alternatives": [{"transcript": "ok", "confidence": 1.0}]}]}}).encode(), "application/json"
            self.send_response(200); self.send_header("content-type", ctype); self.send_header("content-length", str(len(body))); self.end_headers(); self.wfile.write(body)

        def log_message(self, *a): pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(get_settings(), "deepgram_base_url", f"http://127.0.0.1:{srv.server_port}")
    voice.set_transport(None)
    voice._hits.clear()
    yield seen
    srv.shutdown()


BAD_KEYS = {"trailing space": "dgkey123 ", "trailing newline": "dgkey123\n", "trailing CRLF": "dgkey123\r\n",
            "embedded newline": "dgkey\n123", "whitespace only": "   "}


@pytest.mark.parametrize("label", list(BAD_KEYS))
def test_unnormalised_key_still_fails_safely_and_is_diagnosed_for_tts_and_stt(api, local_deepgram, monkeypatch, caplog, label):
    """Safety net: settings now normalise the key, but if a malformed value ever reached the client (set directly here,
    bypassing settings) h11 refuses it. This was the root cause of the production 502; it is reported safely."""
    import logging
    key = BAD_KEYS[label]
    monkeypatch.setattr(get_settings(), "deepgram_api_key", key)
    caplog.set_level(logging.WARNING, logger="twiggy.voice")
    tok = api.token()
    r = api.post(tok, "/api/voice/speak", {"text": "hello", "language": "en"})
    assert r.status_code == 502 and r.json()["error"]["code"] == "VOICE_UNREACHABLE"
    s = post_audio(api, tok)                                           # STT shares _headers(): same failure
    assert s.status_code == 502 and s.json()["error"]["code"] == "VOICE_UNREACHABLE"
    assert local_deepgram == []                                        # never reached the provider
    text = "\n".join(x.getMessage() for x in caplog.records if x.name == "twiggy.voice")
    assert "chain=httpx.LocalProtocolError <- httpcore.LocalProtocolError <- h11.LocalProtocolError" in text
    assert "key metadata (no key material)" in text and "'h11_accepts_header': False" in text
    assert "dgkey" not in text                                          # nothing derived from the key is logged


@pytest.mark.parametrize("key,expected", [
    ("dgkey123 ", {"present": True, "length": 9, "trailing_whitespace": True, "cr_or_lf": False, "h11_accepts_header": False}),
    ("dgkey123\r\n", {"length": 10, "trailing_whitespace": True, "cr_or_lf": True, "h11_accepts_header": False}),
    ("  ", {"whitespace_only": True, "h11_accepts_header": False}),
    ("\"dgkey123\"", {"surrounding_quotes": True, "h11_accepts_header": True}),
    (" dgkey123", {"leading_whitespace": True, "h11_accepts_header": True}),
    ("dgkey123", {"present": True, "length": 8, "leading_whitespace": False, "trailing_whitespace": False, "cr_or_lf": False,
                  "surrounding_quotes": False, "non_ascii": False, "h11_accepts_header": True}),
    ("", {"present": False, "length": 0}),
])
def test_key_diagnostics_report_metadata_only(key, expected):
    d = voice.key_diagnostics(key)
    for k, v in expected.items():
        assert d[k] == v, (k, d)
    assert key.strip(" \r\n\"") == "" or key.strip(" \r\n\"") not in json.dumps(d)   # no key material in the output


def test_startup_warning_has_metadata_but_never_the_key(monkeypatch, caplog):
    import logging
    caplog.set_level(logging.WARNING, logger="twiggy.voice")
    monkeypatch.setattr(get_settings(), "deepgram_api_key", "SECRETVALUE\n")
    voice.log_key_diagnostics()
    msg = " ".join(x.getMessage() for x in caplog.records)
    assert "looks malformed" in msg and "'cr_or_lf': True" in msg and "'length': 12" in msg and "SECRET" not in msg
    caplog.clear()
    monkeypatch.setattr(get_settings(), "deepgram_api_key", "SECRETVALUE")
    voice.log_key_diagnostics()
    monkeypatch.setattr(get_settings(), "deepgram_api_key", "")
    voice.log_key_diagnostics()
    assert not caplog.records                                          # healthy / absent key: silent


def test_clean_key_works_through_real_http_stack_for_tts_and_stt(api, local_deepgram, monkeypatch):
    monkeypatch.setattr(get_settings(), "deepgram_api_key", "dgkey123")
    tok = api.token()
    assert api.post(tok, "/api/voice/speak", {"text": "hello", "language": "en"}).status_code == 200
    assert post_audio(api, tok).status_code == 200
    assert local_deepgram == ["Token dgkey123", "Token dgkey123"]


# ---- settings normalisation (the fix) ----
from pydantic import ValidationError
from app.core.config import Settings


def load_key(raw, monkeypatch=None):
    return Settings(_env_file=None, deepgram_api_key=raw).deepgram_api_key


@pytest.mark.parametrize("raw,expected", [
    ("dgkey123", "dgkey123"),                 # clean key unchanged
    ("  dgkey123", "dgkey123"), ("dgkey123  ", "dgkey123"), ("  dgkey123  ", "dgkey123"),
    ("dgkey123\n", "dgkey123"), ("dgkey123\r\n", "dgkey123"), ("\ndgkey123\n", "dgkey123"), ("\tdgkey123\t", "dgkey123"),
    ("", ""), ("   ", ""), ("\n", ""), (" \r\n ", ""),     # empty / whitespace-only => voice unconfigured
    ('"dgkey123"', '"dgkey123"'), ("'dgkey123'", "'dgkey123'"),   # quotes are NOT silently removed
    ("dg key", "dg key"),                     # inner spaces are not repaired
])
def test_settings_normalise_key(raw, expected):
    assert load_key(raw) == expected


def test_settings_normalise_key_from_environment(monkeypatch):
    monkeypatch.setenv("DEEPGRAM_API_KEY", "dgkey123\r\n")
    assert Settings(_env_file=None).deepgram_api_key == "dgkey123"
    monkeypatch.delenv("DEEPGRAM_API_KEY")
    assert Settings(_env_file=None).deepgram_api_key == ""          # absent => unconfigured, no error


@pytest.mark.parametrize("raw", ["dgkey\n123", "dgkey\r123", "dg\r\nkey", "abc\n\ndef"])
def test_embedded_cr_lf_is_rejected_without_leaking_the_value(raw, monkeypatch):
    with pytest.raises(ValidationError) as ei:                         # direct construction: str()/repr() hide the input
        load_key(raw)
    shown = str(ei.value) + repr(ei.value)
    assert "line break" in shown and "DEEPGRAM_API_KEY" in shown and "dgkey" not in shown and "abc" not in shown and "def" not in shown
    # the app's loader: a clean ConfigError, no raw input anywhere in the exception (message, args, cause, context)
    from app.core.config import ConfigError
    monkeypatch.setenv("DEEPGRAM_API_KEY", raw)
    with pytest.raises(ConfigError) as ce:
        get_settings.__wrapped__()
    e = ce.value
    blob = str(e) + repr(e) + repr(e.args)
    assert "DEEPGRAM_API_KEY" in blob and "line break" in blob
    assert all(part not in blob for part in ("dgkey", "abc", "def"))
    assert e.__cause__ is None and e.__suppress_context__ is True


def test_trim_warning_has_only_a_count(caplog):
    import logging
    caplog.set_level(logging.WARNING, logger="twiggy.config")
    load_key("dgkey123\r\n")
    load_key("dgkey123")                                            # clean key: no warning
    recs = [x.getMessage() for x in caplog.records if x.name == "twiggy.config"]
    assert recs == ["DEEPGRAM_API_KEY had 2 surrounding whitespace character(s); trimmed. Re-enter it without them."]


@pytest.mark.parametrize("raw", ["dgkey123 ", "dgkey123\n", "dgkey123\r\n", "  dgkey123  ", "\ndgkey123\n"])
def test_normalised_key_works_for_tts_and_stt_over_real_http(api, local_deepgram, monkeypatch, caplog, raw):
    import logging
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(get_settings(), "deepgram_api_key", load_key(raw))     # what get_settings() now yields
    tok = api.token()
    r = api.post(tok, "/api/voice/speak", {"text": "hello", "language": "en"})
    assert r.status_code == 200 and r.content == b"ID3fake"
    s = post_audio(api, tok)
    assert s.status_code == 200 and s.json()["transcript"] == "ok"
    assert local_deepgram == ["Token dgkey123", "Token dgkey123"]              # exactly the clean key reached the provider
    assert "dgkey123" not in caplog.text and "dgkey123" not in r.text and "dgkey123" not in s.text


def test_whitespace_only_key_disables_voice_gracefully(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "deepgram_api_key", load_key("  \n"))
    tok = api.token()
    assert api.get(tok, "/api/voice/config").json()["stt"] is False
    assert api.post(tok, "/api/voice/speak", {"text": "hi", "language": "en"}).json()["error"]["code"] == "VOICE_NOT_CONFIGURED"
    assert post_audio(api, tok).json()["error"]["code"] == "VOICE_NOT_CONFIGURED"
    assert voice.key_diagnostics()["present"] is False


def test_no_startup_warning_for_valid_or_absent_key_but_warning_for_quotes(monkeypatch, caplog):
    import logging
    caplog.set_level(logging.WARNING, logger="twiggy.voice")
    for k in ("dgkey123", ""):
        monkeypatch.setattr(get_settings(), "deepgram_api_key", load_key(k))
        voice.log_key_diagnostics()
    assert not caplog.records
    monkeypatch.setattr(get_settings(), "deepgram_api_key", load_key('"dgkey123"'))
    voice.log_key_diagnostics()
    msg = " ".join(x.getMessage() for x in caplog.records)
    assert "looks malformed" in msg and "'surrounding_quotes': True" in msg and "dgkey" not in msg
