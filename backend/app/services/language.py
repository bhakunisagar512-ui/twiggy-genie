"""English / Hindi support: a user language preference (en | hi | auto) and cheap, deterministic detection."""
import re

LANGUAGES = ("en", "hi", "auto")
_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
# Romanised Hindi ("Hinglish"). Conservative: needs >= 2 distinct hits so ordinary English isn't misdetected.
_HINGLISH = {"mujhe", "chahiye", "chahie", "kya", "hai", "hain", "nahi", "nahin", "karo", "kijiye", "kar", "do", "dena", "bhai",
             "aur", "ek", "dono", "mera", "meri", "mere", "apna", "khana", "paneer", "accha", "acha", "thoda", "jaldi",
             "bhejo", "bhej", "haan", "kitna", "kitne", "abhi", "wala", "wali", "se", "ko", "ka", "ki", "ke", "mein", "me",
             "kahan", "kab", "batao", "dikhao", "lagao", "rupaye", "rupay", "tak", "sirf", "bina"}
_STRONG = {"mujhe", "chahiye", "chahie", "nahi", "nahin", "karo", "kijiye", "batao", "dikhao", "bhejo", "haan", "kitna", "kitne",
           "rupaye", "khana", "jaldi", "abhi"}


def detect(text: str) -> str:
    """'hi' for Devanagari or Hinglish text, else 'en'."""
    t = text or ""
    letters = sum(c.isalpha() for c in t)
    if letters and len(_DEVANAGARI.findall(t)) / letters >= 0.25:
        return "hi"
    words = set(re.findall(r"[a-z]+", t.lower()))
    hits = words & _HINGLISH
    if len(hits) >= 2 and hits & _STRONG:
        return "hi"
    return "en"


def resolve(pref: str | None, text: str = "") -> str:
    """Effective reply language ('en' or 'hi') for one message."""
    if pref in ("en", "hi"):
        return pref
    return detect(text)


INSTRUCTIONS = {
    "en": "Reply language: English.",
    "hi": ("Reply language: Hindi in Devanagari script (simple, friendly). Keep restaurant/dish names, ₹ prices and IDs exactly as the "
           "tools return them. Tool arguments (search queries, ids) stay in English/as stored: translate the user's Hindi food words "
           "to the English dish names used in the menu when searching (e.g. पनीर बटर मसाला -> paneer butter masala). "
           "Hindi or Hinglish yes-words (हाँ, कन्फर्म, ऑर्डर कर दो, haan) count as confirmation exactly like English ones; "
           "the same safety rules apply."),
}
