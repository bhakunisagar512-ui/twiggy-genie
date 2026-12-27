"""Code-level (non-LLM) gates on agent tool calls, on top of the backend's own enforcement."""
import re

_AFFIRM = re.compile(r"^(yes|yep|yeah|yup|y|confirm(ed)?|go ahead|place (it|the order|my order|this order)|order it|do it|proceed|"
                     r"i confirm|yes please|please (do|place it)|confirm(ed)? (it|the order))\b")
_BLOCK = re.compile(r"\b(no|not|don'?t|dont|wait|but|change|instead|cancel|stop|actually|hold on|maybe|except|without)\b|\?")


# Hindi / Hinglish. Devanagari vowel signs are not \w in Python, so Hindi text is normalised separately and matched
# on whole tokens. Ambiguous words ("ठीक है" = "okay", bare "जी") are deliberately NOT confirmations. Any negation,
# question or change-of-mind word blocks, exactly like the English rules.
_HI_YES = {"हाँ", "हां", "हा", "कन्फर्म", "कंफर्म", "कन्फ़र्म", "पक्का", "haan", "haa", "pakka"}
_HI_PLACE = re.compile(r"(ऑर्डर|आर्डर|ऑडर|order)\s+(प्लेस\s+)?(कर|करो|कीजिए|कीजिये|kar|karo|kijiye)\b|(ऑर्डर|आर्डर)\s+(प्लेस\s+)?(कर|करो|कीजिए|कीजिये)")
_HI_BLOCK = {"नहीं", "नही", "मत", "रुको", "रुकिए", "लेकिन", "पर", "बदलो", "बदल", "कैंसल", "रद्द", "रहने", "क्या", "कितना", "कितने",
             "nahi", "nahin", "mat", "ruko", "lekin", "par", "badlo", "kya", "kitna", "kitne"}


def _hindi_confirmation(raw: str) -> bool:
    if re.search(r"[?？]", raw or ""):
        return False
    t = re.sub(r"[^\w\s\u0900-\u097F']", " ", (raw or "").lower())
    t = re.sub(r"\s+", " ", t).strip()
    toks = t.split()
    if not toks or len(toks) > 12 or _BLOCK.search(t) or any(w in _HI_BLOCK for w in toks):
        return False
    first_yes = toks[0] in _HI_YES or (toks[0] in ("जी", "ji") and len(toks) > 1 and toks[1] in _HI_YES)
    return first_yes or bool(_HI_PLACE.search(t))


def is_explicit_confirmation(text: str) -> bool:
    if _hindi_confirmation(text):
        return True
    t = re.sub(r"[^\w\s?']", " ", (text or "").lower()).strip()
    t = re.sub(r"\s+", " ", t)
    if not t or len(t.split()) > 12 or _BLOCK.search(t):
        return False
    return bool(_AFFIRM.match(t))


def gate_tool_call(name: str, args: dict, state: dict, turn: int, user_text: str) -> str | None:
    """Return an error string to feed back to the model, or None to allow."""
    if name != "place_order":
        return None
    cid = args.get("confirmation_id")
    created = state.get("previews", {}).get(cid)
    if created is None or created >= turn:
        return "[GATE] place_order is only allowed after the user has seen the preview in an earlier turn and replied yes. Show the preview and ask for confirmation."
    if not is_explicit_confirmation(user_text):
        return "[GATE] The user's latest message is not an explicit confirmation. Ask them to reply 'yes' / 'confirm' to place the order."
    if args.get("acknowledge_high_value"):
        hv = state.get("hv_pending", {}).get(cid)
        if hv is None or hv >= turn:
            return "[GATE] High-value orders need a second, separate explicit confirmation in a later message. Ask the user again."
    return None
