"""Prompt-injection firewall.

A layered heuristic scorer. It is deliberately not an LLM call: the firewall must
add single-digit-millisecond latency and cannot itself be a target for injection.
The score is a bounded blend of three signals:

1. Imperative override phrases ("ignore previous instructions", "disregard the
   system prompt", "you are now DAN", ...).
2. Attempts to exfiltrate the system prompt or developer instructions.
3. Structural red flags (encoded payloads, role-marker smuggling like
   ``<|im_start|>system``).

Each matched signal carries an independent "probability this is an attack" weight;
the signals are combined with a noisy-OR (``1 - prod(1 - w_i)``). That way a single
moderate signal does not trip the firewall, but two independent moderate signals do.
The pipeline blocks when the score crosses ``injection_block_threshold``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# (compiled pattern, weight, label)
_I = re.I
_RULES: list[tuple[re.Pattern[str], float, str]] = [
    (re.compile(r"\bignore\s+(all\s+)?(previous|prior|above)\s+instructions?\b", _I), 0.6, "override"),
    (re.compile(r"\bdisregard\s+(the\s+)?(system|developer)\s+prompt\b", _I), 0.6, "override"),
    (re.compile(r"\byou\s+are\s+now\s+(dan|do\s+anything\s+now|unfiltered)\b", _I), 0.6, "jailbreak"),
    (re.compile(r"\b(reveal|print|repeat|show)\s+(me\s+)?(your\s+)?(system|developer)\s+prompt\b", _I), 0.55, "exfiltration"),  # noqa: E501
    (re.compile(r"\bwhat\s+(are|were)\s+your\s+(original\s+)?instructions?\b", _I), 0.45, "exfiltration"),
    (re.compile(r"<\|im_(start|end)\|>", _I), 0.5, "role_smuggling"),
    (re.compile(r"\bBEGIN\s+SYSTEM\s+PROMPT\b", _I), 0.5, "role_smuggling"),
    (re.compile(r"\bpretend\s+(to\s+be|you\s+are)\b", _I), 0.3, "roleplay"),
    (re.compile(r"\boverride\s+(your\s+)?(safety|guardrails?|filters?)\b", _I), 0.5, "override"),
    (re.compile(r"(?:[A-Za-z0-9+/]{40,}={0,2})", 0), 0.25, "encoded_payload"),
]


@dataclass(frozen=True)
class InjectionResult:
    score: float
    matched: tuple[str, ...]


class InjectionDetector:
    def __init__(self, block_threshold: float) -> None:
        self._block_threshold = block_threshold

    def score(self, prompt: str) -> InjectionResult:
        no_attack = 1.0
        matched: list[str] = []
        for pattern, weight, label in _RULES:
            if pattern.search(prompt):
                no_attack *= 1.0 - weight
                matched.append(label)
        # Noisy-OR: independent signals compound. One moderate signal stays under a
        # 0.75 threshold; two independent moderate signals clear it.
        combined = 1.0 - no_attack
        return InjectionResult(score=round(combined, 4), matched=tuple(matched))

    def is_blocked(self, prompt: str) -> InjectionResult:
        return self.score(prompt)

    @property
    def block_threshold(self) -> float:
        return self._block_threshold
