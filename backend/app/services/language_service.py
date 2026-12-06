"""Language detection and natural Roman Urdu / English response helpers."""

import re

URDU_SCRIPT_RE = re.compile(r"[\u0600-\u06FF]")

ROMAN_URDU_MARKERS = {
    "mujhe", "mujh", "mera", "meri", "mere", "chahiye", "chahta", "chahti",
    "kya", "hai", "hain", "hoon", "ho", "nahi", "na", "karna", "karo", "karein",
    "kijiye", "dikhao", "dikha", "batao", "bata", "batayein", "kitna", "kitni",
    "kitne", "kaun", "kahan", "kab", "kaise", "abhi", "aaj", "kal", "bhai",
    "yaar", "madad", "shikayat", "paise", "paisay", "waqt", "wapas", "mansookh",
    "mein", "par", "se", "ka", "ki", "ke", "ko", "aur", "lekin", "magar",
    "deduct", "hui", "hua", "baat", "insaan", "numainda", "booking", "status",
    "please", "bhejo", "chahie", "zaroorat", "masla", "maslay",
}

PURE_ROMAN_URDU_WORDS = {
    "mujhe", "mujh", "mera", "meri", "mere", "chahiye", "chahta", "chahti",
    "kya", "hai", "hain", "hoon", "nahi", "karna", "karo", "karein", "kijiye",
    "dikhao", "batao", "batayein", "kitna", "kitni", "kitne", "kaun", "kahan",
    "abhi", "aaj", "kal", "madad", "shikayat", "paise", "paisay", "waqt",
    "wapas", "mansookh", "mein", "hui", "hua", "baat", "insaan", "numainda",
    "bhejo", "chahie", "zaroorat", "masla", "maslay", "ke", "liye", "kar", "dein",
    "karni", "aapki", "ki", "ka", "ko",
}

ENGLISH_WORDS = {
    "i", "need", "want", "find", "book", "check", "show", "please", "what",
    "is", "the", "my", "booking", "status", "policy", "refund", "cancel",
    "provider", "available", "slots", "wallet", "balance", "pay", "from",
    "near", "in", "for", "with", "human", "representative", "complaint",
    "support", "doctor", "appointment", "electrician", "plumber", "help",
    "deducted", "but", "not", "confirmed", "unresolved",
}

TOKEN_RE = re.compile(r"[a-zA-Z]+")


def detect_explicit_language_switch(message: str) -> str | None:
    """Detect if the user explicitly requested a language switch."""
    lowered = message.lower()
    if any(p in lowered for p in ("roman urdu", "roman-urdu", "urdu mein", "urdu me ", "speak urdu")):
        return "Roman Urdu"
    if any(p in lowered for p in ("in english", "speak english", "english please", "english mein", "english me ")):
        return "English"
    if any(p in lowered for p in ("mixed", "hinglish", "urdu and english")):
        return "Mixed"
    return None


def detect_language(message: str, fallback_language: str = "English") -> str:
    """
    Detect whether a message is English, Roman Urdu, Mixed, or Urdu script.

    Falls back to the user's persisted preferred language if the message is too
    short or ambiguous (e.g., a bare provider ID or slot timestamp).
    """
    explicit = detect_explicit_language_switch(message)
    if explicit:
        return explicit

    if URDU_SCRIPT_RE.search(message):
        return "Urdu"

    tokens = [t.lower() for t in TOKEN_RE.findall(message)]
    if not tokens:
        return fallback_language or "English"

    ru_hits = sum(1 for t in tokens if t in PURE_ROMAN_URDU_WORDS)
    en_hits = sum(1 for t in tokens if t in ENGLISH_WORDS and t not in PURE_ROMAN_URDU_WORDS)

    if ru_hits >= 2 and en_hits >= 2:
        return "Mixed"
    if ru_hits >= 1 and en_hits >= 2:
        return "Mixed"
    if ru_hits >= 1:
        return "Roman Urdu"
    if en_hits >= 1:
        return "English"
    return fallback_language or "English"


def is_roman_urdu_mode(language: str | None) -> bool:
    """Return True when responses should be phrased in natural Roman Urdu (or Mixed)."""
    if not language:
        return False
    return language.strip().lower() in {"roman urdu", "mixed", "urdu"}
