"""Narrow redaction. Patterns follow TeleScribe without importing it."""

from __future__ import annotations

import re

REDACTED = "[REDACTED]"

_PRIVATE_KEY = re.compile(
    r"-----BEGIN(?: [A-Z]+)* PRIVATE KEY-----[\s\S]*?-----END(?: [A-Z]+)* PRIVATE KEY-----"
)
_OPENAI_KEY = re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b")
_XAI_KEY = re.compile(r"\bxai-[A-Za-z0-9_-]{8,}\b")
_GITHUB = re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b|\bgh[pousr]_[A-Za-z0-9_]{20,}\b")
_AWS = re.compile(r"\bAKIA[0-9A-Z]{16}\b")
_SLACK = re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")
_BEARER = re.compile(r"(?i)(\bauthorization\s*:\s*)?(\bbearer\s+)[\"']?([^\s,;\"']+)[\"']?")
_INLINE_SECRET = re.compile(
    r"(?i)(\b(?:api[ _-]?key|access[ _-]?token|auth(?:entication|orization)?[ _-]?token|"
    r"token|secret|password|passphrase|private[ _-]?key)\s*(?::|=|\bis\b)\s*[\"']?)"
    r"([^\s,;\"']+)([\"']?)"
)
_OTP = re.compile(
    r"(?i)(\b(?:otp|one-time code|verification code|code)\b\s*(?:is|:)?\s*)(\d{4,8})\b"
)
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")
_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
_PHONE = re.compile(
    r"(?<!\w)(?:\+\d[\d .()/-]{5,}\d|(?:\+?1[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]\d{3}[ .-]\d{4}|\d{10})(?!\w)"
)
_KEY_NAME = re.compile(
    r"(?i)(api[ _-]?key|access[ _-]?token|auth(?:entication|orization)?[ _-]?token|"
    r"token|secret|password|passphrase|private[ _-]?key)"
)


def _luhn(digits: str) -> bool:
    total = 0
    flip = False
    for char in reversed(digits):
        digit = int(char)
        if flip:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
        flip = not flip
    return total % 10 == 0


def _redact_cards(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", match.group(0))
        if 13 <= len(digits) <= 19 and _luhn(digits):
            return REDACTED
        return match.group(0)

    return _CARD.sub(replace, value)


def _label(prefix: str) -> str:
    match = _KEY_NAME.search(prefix)
    raw = match.group(1) if match else "inline"
    return re.sub(r"[^a-z0-9]+", "_", raw.lower()).strip("_")


def redact_text(value: str, *, broad: bool = False) -> str:
    masked, _events = mask_sensitive(value, broad=broad)
    return masked


def _already(value: str) -> bool:
    return value == REDACTED or value.startswith(REDACTED)


def mask_sensitive(text: str, *, broad: bool = False) -> tuple[str, list[tuple[str, int]]]:
    """Mask the same narrow matches as redact_text.

    Skip a value that is already the marker. Return the new text and one
    (pattern name, 1-based line) per replacement. The matched value is not included.
    """
    events: list[tuple[str, int]] = []

    def apply(pattern: re.Pattern[str], current: str, replace):
        def wrapper(match: re.Match[str]) -> str:
            new, name = replace(match)
            if name is None or new == match.group(0):
                return match.group(0)
            events.append((name, current.count("\n", 0, match.start()) + 1))
            return new

        return pattern.sub(wrapper, current)

    def whole(name: str):
        def replace(match: re.Match[str]) -> tuple[str, str | None]:
            if _already(match.group(0)):
                return match.group(0), None
            return REDACTED, name

        return replace

    def bearer(match: re.Match[str]) -> tuple[str, str | None]:
        token = match.group(3)
        if _already(token):
            return match.group(0), None
        return f"{match.group(1) or ''}{match.group(2)}{REDACTED}", "bearer"

    def inline(match: re.Match[str]) -> tuple[str, str | None]:
        if _already(match.group(2)):
            return match.group(0), None
        return match.group(1) + REDACTED + match.group(3), _label(match.group(1))

    def otp(match: re.Match[str]) -> tuple[str, str | None]:
        if _already(match.group(2)):
            return match.group(0), None
        return match.group(1) + REDACTED, "otp"

    def card(match: re.Match[str]) -> tuple[str, str | None]:
        digits = re.sub(r"\D", "", match.group(0))
        if not (13 <= len(digits) <= 19 and _luhn(digits)) or _already(match.group(0)):
            return match.group(0), None
        return REDACTED, "card"

    text = apply(_PRIVATE_KEY, text, whole("private_key"))
    text = apply(_OPENAI_KEY, text, whole("openai_key"))
    text = apply(_XAI_KEY, text, whole("xai_key"))
    text = apply(_GITHUB, text, whole("github"))
    text = apply(_AWS, text, whole("aws"))
    text = apply(_SLACK, text, whole("slack"))
    text = apply(_JWT, text, whole("jwt"))
    text = apply(_BEARER, text, bearer)
    text = apply(_INLINE_SECRET, text, inline)
    text = apply(_OTP, text, otp)
    text = apply(_CARD, text, card)
    text = apply(_IBAN, text, whole("iban"))
    if broad:
        text = apply(_EMAIL, text, whole("email"))
        text = apply(_PHONE, text, whole("phone"))
    return text, events
