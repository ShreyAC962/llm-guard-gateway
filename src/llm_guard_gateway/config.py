"""Central configuration, loaded from environment variables.

Nothing is hardcoded. The gateway reads a single ``LLMGUARD_PROFILE`` switch:

* ``local`` (default): fully in-memory, offline, no external dependencies. This is
  the profile the test-suite and the benchmark run against.
* ``prod``: production adapters are wired instead (Redis rate limiter, Postgres
  + pgvector semantic cache, Kafka audit sink, Azure OpenAI). Those adapters live
  behind the same interfaces so no call-site changes when the profile flips.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LLMGUARD_", env_file=".env", extra="ignore")

    profile: Literal["local", "prod"] = "local"

    # Semantic cache
    cache_enabled: bool = True
    cache_similarity_threshold: float = Field(default=0.92, ge=0.0, le=1.0)
    cache_max_entries: int = Field(default=10_000, gt=0)

    # Per-tenant token budget (token-bucket refilled continuously)
    budget_tokens_per_minute: int = Field(default=6_000, gt=0)
    budget_burst: int = Field(default=1_500, ge=0)

    # Injection firewall: block when score >= threshold
    injection_block_threshold: float = Field(default=0.75, ge=0.0, le=1.0)

    # Production-only adapter settings (ignored in local profile)
    redis_url: str = "redis://localhost:6379/0"
    pg_dsn: str = "postgresql://llmguard:llmguard@localhost:5432/llmguard"
    kafka_bootstrap: str = "localhost:9092"


@lru_cache
def get_settings() -> Settings:
    return Settings()
