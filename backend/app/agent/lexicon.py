"""Recognise a clean "yes" / "no" in English, Hindi and Hinglish. Used by the code-level order gate."""

import re
import unicodedata

_NEGATIVE = {"no", "nope", "nah", "nahi", "nahin", "mat", "cancel", "ruko", "wait", "stop", "dont", "never",
             "abort", "hold", "not"}  # "na" is excluded: "kar do na" means "please do it"
_NEGATIVE_PHRASES = ("not yet", "not now", "mat karo", "rehne do")
_NEGATIVE |= {"नहीं", "नही", "ना", "मत", "रुको", "रुकिए", "कैंसल"}
_EDIT = {"but", "change", "swap", "instead", "lekin", "par", "badlo", "replace", "remove", "add", "make", "less",
         "more", "another", "different", "without", "except"}
_STRONG = {"yes", "y", "yeah", "yep", "yup", "ya", "confirm", "confirmed", "ok", "okay", "k", "sure", "haan", "haa",
           "han", "ha", "ji", "chalega", "theek", "thik", "kar", "place", "ahead", "proceed", "absolutely",
           "definitely", "correct", "right", "perfect", "great", "bilkul", "zaroor", "agree", "agreed", "works",
           "approve", "approved",
           "हाँ", "हां", "हा", "जी", "ठीक", "बिल्कुल", "ज़रूर", "जरूर", "कर"}
_FILLER = {"please", "pls", "go", "it", "the", "order", "do", "hai", "now", "that", "this", "one", "all", "good",
           "fine", "sounds", "thanks", "thank", "you", "dijiye", "karo", "de", "na", "bhai", "sir", "boss", "and",
           "is", "looks", "lets", "let", "s", "us", "ji", "i", "im", "am", "with", "me", "for", "happy", "totally", "है", "दो", "दीजिए", "करो", "ऑर्डर"}


def _tokens(text: str) -> list[str]:
    """Split on whitespace and punctuation only, so every other symbol (digits, other scripts, emoji)
    survives as a token and an unknown token makes the message "not a clean yes" (fail closed)."""
    t = unicodedata.normalize("NFKC", text).lower().replace("'", "").replace("’", "")
    t = re.sub(r"[\s.,!;:\-–—()\[\]\"“”]+", " ", t)
    return [w for w in t.split(" ") if w]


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
    if toks == ["done"]:  # "done" alone is a yes; "I'm done" / "done for now" mean stop
        return True
    if not toks or any(t in _EDIT for t in toks):
        return False
    return all(t in _STRONG or t in _FILLER for t in toks) and any(t in _STRONG for t in toks)


_HINDI_WORDS = {
    "kuch", "kuchh", "chahiye", "chaiye", "mujhe", "muje", "hai", "hain", "ke", "ka", "ki", "ko", "andar", "liye",
    "karo", "kar", "do", "dena", "dedo", "haan", "nahi", "nahin", "accha", "acha", "achha", "sa", "wala", "wali",
    "bhai", "yaar", "aur", "bhi", "mein", "me", "se", "tak", "jaldi", "khana", "khaana", "thoda", "zyada", "kam",
    "bahut", "bohot", "abhi", "kya", "kaun", "kitna", "chalega", "theek", "thik", "batao", "dikhao", "lao",
    "mangao", "mangwa", "bhejo", "hum", "humein", "mera", "meri", "apna", "teekha", "tikha", "mirchi",
}
# English words that collide with romanised Hindi; never count them as Hindi on their own
_AMBIGUOUS = {"do", "me", "se", "ka", "ki", "sa", "hai", "bhi", "kar", "ko", "mein"}


def detect_language(text: str) -> str:
    """'hindi' (Devanagari), 'hinglish' (romanised Hindi words), else 'english'."""
    if re.search(r"[\u0900-\u097F]", text):
        return "hindi"
    toks = re.findall(r"[a-z]+", text.lower())
    strong = [t for t in toks if t in _HINDI_WORDS and t not in _AMBIGUOUS]
    weak = [t for t in toks if t in _AMBIGUOUS]
    if strong or len(weak) >= 2:
        return "hinglish"
    return "english"
