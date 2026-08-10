"""PII redaction.

Runs before the prompt leaves the trust boundary for the model provider. Emails,
US phone numbers, credit-card-shaped digit runs, SSNs, and IPv4 addresses are
replaced with typed placeholders. The redaction is applied to the text that is
sent onward and to the text that is written to the audit log, so raw PII is never
persisted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("CREDIT_CARD", re.compile(r"\b(?:\d[ -]?){13,16}\b")),
    ("PHONE", re.compile(r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b")),
    ("IP", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
]


@dataclass(frozen=True)
class RedactionResult:
    text: str
    redacted: bool
    counts: dict[str, int]


def redact(text: str) -> RedactionResult:
    counts: dict[str, int] = {}
    out = text
    for label, pattern in _PATTERNS:
        out, n = pattern.subn(f"[{label}]", out)
        if n:
            counts[label] = counts.get(label, 0) + n
    return RedactionResult(text=out, redacted=bool(counts), counts=counts)
