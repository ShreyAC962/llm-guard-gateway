"""Request and response schemas for the gateway API."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class Decision(StrEnum):
    ALLOWED = "allowed"
    BLOCKED_INJECTION = "blocked_injection"
    BLOCKED_BUDGET = "blocked_budget"


class GuardRequest(BaseModel):
    tenant: str = Field(
        ..., min_length=1, max_length=128, description="Calling tenant / API key id"
    )
    prompt: str = Field(..., min_length=1, max_length=32_000)
    max_tokens: int = Field(default=256, gt=0, le=4096)


class GuardResponse(BaseModel):
    decision: Decision
    completion: str | None = None
    cache_hit: bool = False
    injection_score: float = 0.0
    pii_redacted: bool = False
    tokens_charged: int = 0
    latency_ms: float = 0.0
    reason: str | None = None
