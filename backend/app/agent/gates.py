"""Code-level (non-LLM) gates on agent tool calls, on top of the backend's own enforcement."""
import re

_AFFIRM = re.compile(r"^(yes|yep|yeah|yup|y|confirm(ed)?|go ahead|place (it|the order|my order|this order)|order it|do it|proceed|"
                     r"i confirm|yes please|please (do|place it)|confirm(ed)? (it|the order))\b")
_BLOCK = re.compile(r"\b(no|not|don'?t|dont|wait|but|change|instead|cancel|stop|actually|hold on|maybe|except|without)\b|\?")


def is_explicit_confirmation(text: str) -> bool:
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
