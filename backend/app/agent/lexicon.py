"""Recognise a clean "yes" / "no" in English, Hindi and Hinglish. Used by the code-level order gate."""

import re

_NEGATIVE = {"no", "nope", "nah", "nahi", "nahin", "mat", "cancel", "ruko", "wait", "stop", "dont", "never",
             "abort", "hold"}  # "na" is excluded: "kar do na" means "please do it"
_NEGATIVE_PHRASES = ("not yet", "not now", "mat karo", "rehne do")
_EDIT = {"but", "change", "swap", "instead", "lekin", "par", "badlo", "replace", "remove", "add", "make", "less",
         "more", "another", "different", "without", "except"}
_STRONG = {"yes", "y", "yeah", "yep", "yup", "ya", "confirm", "confirmed", "ok", "okay", "k", "sure", "haan", "haa",
           "han", "ha", "ji", "done", "chalega", "theek", "thik", "kar", "place", "ahead", "proceed", "absolutely",
           "definitely", "correct", "right", "perfect", "great", "bilkul", "zaroor"}
_FILLER = {"please", "pls", "go", "it", "the", "order", "do", "hai", "now", "that", "this", "one", "all", "good",
           "fine", "sounds", "thanks", "thank", "you", "dijiye", "karo", "de", "na", "bhai", "sir", "boss", "and",
           "is", "looks", "lets", "let", "s", "us", "ji"}


def _tokens(text: str) -> list[str]:
    t = text.lower().replace("'", "").replace("’", "")
    return re.findall(r"[a-z]+", t)


def is_negative(text: str) -> bool:
    low = text.lower()
    if any(p in low for p in _NEGATIVE_PHRASES):
        return True
    return any(tok in _NEGATIVE for tok in _tokens(text))


def is_affirmative(text: str) -> bool:
    """True only for a clean confirmation: no question, no negation, no edit request."""
    if not text or "?" in text or is_negative(text):
        return False
    toks = _tokens(text)
    if not toks or any(t in _EDIT for t in toks):
        return False
    return all(t in _STRONG or t in _FILLER for t in toks) and any(t in _STRONG for t in toks)
