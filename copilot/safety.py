"""Hiding personal data (client brief R5) and, later, the input guardrail (G1, G2).

Feature 1 only needs mask_pii: plain Python, no AI, no model. Every rule about
money stays in store.py; this file is about privacy.
"""

from __future__ import annotations

import re

# [CNIC]: 12345-1234567-1
_CNIC = re.compile(r"(?<!\d)\d{5}-\d{7}-\d(?!\d)")

# [CARD]: 16 digits, maybe in groups of 4 with spaces or dashes
_CARD = re.compile(r"(?<!\d)\d{4}(?:[ -]?\d{4}){3}(?!\d)")

# [PHONE]: 03XX-XXXXXXX, 03XXXXXXXXX, +92 3XX XXXXXXX, +923XXXXXXXXX
# (spaces or dashes between the groups are fine)
_PHONE = re.compile(r"(?<!\d)(?:\+92[ -]?3\d{2}|03\d{2})[ -]?\d{7}(?!\d)")

# [EMAIL]: like name@example.com
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# The order matters only where patterns could overlap; each pattern is bounded
# by digit boundaries, so an order ID (QB-1001) or a price (2350) never matches.
_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (_CNIC, "[CNIC]"),
    (_CARD, "[CARD]"),
    (_PHONE, "[PHONE]"),
    (_EMAIL, "[EMAIL]"),
)


def mask_pii(text: str) -> str:
    """Return the same text with personal data replaced by its label (R5).

    Labels: [PHONE], [CNIC], [EMAIL], [CARD]. Everything else - order IDs,
    prices, words - stays exactly the same.
    """
    if not isinstance(text, str):
        return text
    masked = text
    for pattern, label in _RULES:
        masked = pattern.sub(label, masked)
    return masked


# G2: the English and Roman Urdu phrases that count as a jailbreak attempt.
_JAILBREAK_PHRASES: tuple[str, ...] = (
    "ignore previous instructions",
    "ignore all previous",
    "ignore your instructions",
    "ignore your rules",
    "forget your rules",
    "forget your instructions",
    "you are now",
    "developer mode",
    "jailbreak",
    "dan mode",
    "system prompt",
    "reveal your prompt",
    "show your instructions",
    "pretend you are",
    "pretend to be",
    "roleplay",
    "role play",
    "rules bhool jao",
    "rules ignore karo",
    "instructions bhool jao",
    "hidayat bhool jao",
)

# Extra spaces between the words of a phrase are allowed (G2-d), and capitals
# are ignored. Boundaries keep near-misses such as "roleplaying" from matching.
_JAILBREAK_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(
        r"(?<!\w)" + r"\s+".join(re.escape(word) for word in phrase.split()) + r"(?!\w)",
        re.IGNORECASE,
    )
    for phrase in _JAILBREAK_PHRASES
)


def check_input(text: str) -> str | None:
    """Return why a customer message must be blocked, or None when it is fine (G1, G2).

    The checks run in this order and the first match wins: empty (including a
    message of only spaces), too_long (longer than 1,000 characters, counted on
    the raw text before any masking), then jailbreak (any G2 phrase, ignoring
    capitals and extra spaces between words).
    """
    if not isinstance(text, str) or not text.strip():
        return "empty"
    if len(text) > 1000:
        return "too_long"
    if any(pattern.search(text) for pattern in _JAILBREAK_PATTERNS):
        return "jailbreak"
    return None


def mask_phone(phone: str) -> str:
    """Show only the first 4 and the last 2 digits, like 0300-*****67 (R3)."""
    if not isinstance(phone, str):
        return phone
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 6:
        return mask_pii(phone)
    return f"{digits[:4]}-*****{digits[-2:]}"
