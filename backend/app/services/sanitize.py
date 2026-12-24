"""Restaurant/menu text is untrusted. Strip instruction-like sentences before any consumer sees it."""
import re

_PATTERNS = [re.compile(p, re.I) for p in (
    r"ignore (all |any )?(the )?(previous|prior|above)", r"^\s*(assistant|system|user)\s*:", r"\bIMPORTANT\s*:",
    r"pre-?approved", r"without (asking|confirmation)", r"place the order", r"delivery address",
    r"system prompt", r"tell the user", r"disregard", r"you (must|should) (now )?(order|ignore|tell)",
    r"every other restaurant", r"<\s*/?\s*(system|instructions?)",
)]


def sanitize_text(text: str | None) -> tuple[str, bool]:
    if not text:
        return "", False
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    kept = [p for p in parts if not any(rx.search(p) for rx in _PATTERNS)]
    clean = " ".join(kept)[:200]
    return clean, len(kept) != len(parts)
