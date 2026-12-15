"""Narrow redaction. No other package is imported."""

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


def redact_text(value: str, *, broad: bool = False) -> str:
    value = _PRIVATE_KEY.sub(REDACTED, value)
    value = _OPENAI_KEY.sub(REDACTED, value)
    value = _XAI_KEY.sub(REDACTED, value)
    value = _GITHUB.sub(REDACTED, value)
    value = _AWS.sub(REDACTED, value)
    value = _SLACK.sub(REDACTED, value)
    value = _JWT.sub(REDACTED, value)
    value = _BEARER.sub(lambda match: f"{match.group(1) or ''}{match.group(2)}{REDACTED}", value)
    value = _INLINE_SECRET.sub(r"\1" + REDACTED + r"\3", value)
    value = _OTP.sub(r"\1" + REDACTED, value)
    value = _redact_cards(value)
    value = _IBAN.sub(REDACTED, value)
    if broad:
        value = _EMAIL.sub(REDACTED, value)
        value = _PHONE.sub(REDACTED, value)
    return value
