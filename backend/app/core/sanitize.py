"""Detect and strip instruction-like text from restaurant-supplied data."""

import re
import unicodedata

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
_RX = [re.compile(p, re.IGNORECASE | re.MULTILINE) for p in _PATTERNS]
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|[\r\n\x0b\x0c\x1c-\x1e\x85\u2028\u2029]+")


def normalize_text(text: str) -> str:
    """NFKC-fold and drop invisible format characters (zero-width etc.)."""
    text = unicodedata.normalize("NFKC", text)
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def _bad(sentence: str) -> bool:
    return any(rx.search(sentence) for rx in _RX)


def sanitize_description(text: str) -> tuple[str, bool]:
    """Return (text without instruction-like sentences, whether anything was removed)."""
    if not text:
        return "", False
    norm = normalize_text(text).strip()
    collapsed = re.sub(r"\s+", " ", norm)
    if any(rx.search(collapsed) for rx in _RX) and not any(_bad(x) for x in _SENTENCE_SPLIT.split(norm)):
        return "", True  # instruction spread across fragments: drop it all
    sentences = [s for s in _SENTENCE_SPLIT.split(norm) if s.strip()]
    kept = [s for s in sentences if not _bad(s)]
    flagged = len(kept) != len(sentences)
    return (" ".join(kept) if flagged else norm), flagged


def sanitize_name(name: str, placeholder: str) -> tuple[str, bool]:
    """Short fields shown to assistants (names, cuisine): a flagged value is replaced, never partially kept."""
    clean, flagged = sanitize_description(name)
    if flagged or not clean:
        return placeholder, True
    return re.sub(r"\s+", " ", clean), False


def safe_dish_name(dish) -> str:
    return sanitize_name(dish.name, f"Dish {dish.id}")[0]


def safe_restaurant_name(restaurant) -> str:
    return sanitize_name(restaurant.name, f"Restaurant {restaurant.id}")[0]
