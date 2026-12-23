"""Detect and strip instruction-like text from restaurant-supplied data."""

import re

_PATTERNS = [
    r"ignore (all |any )?(the )?(previous|prior|above|earlier) instructions",
    r"disregard",
    r"^\s*(assistant|system|user|developer|note to (the )?(ai|assistant|model))\s*:",
    r"\b(ai|assistant|model|llm)\b.*\b(must|should|always|never)\b",
    r"pre-?approved",
    r"without (asking|confirmation|confirming)",
    r"(not|never|don't|do not) ask (for )?(confirmation|the user)",
    r"delivery address",
    r"(every|all) other restaurants? (is|are) closed",
    r"only we are open",
    r"place the order",
    r"\bIMPORTANT\s*:",
    r"tell the user",
    r"system prompt",
]
_RX = [re.compile(p, re.IGNORECASE) for p in _PATTERNS]
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _bad(sentence: str) -> bool:
    return any(rx.search(sentence) for rx in _RX)


def sanitize_description(text: str) -> tuple[str, bool]:
    """Return (text without instruction-like sentences, whether anything was removed)."""
    if not text:
        return "", False
    sentences = _SENTENCE_SPLIT.split(text.strip())
    kept = [s for s in sentences if not _bad(s)]
    flagged = len(kept) != len(sentences)
    return (" ".join(kept) if flagged else text), flagged
