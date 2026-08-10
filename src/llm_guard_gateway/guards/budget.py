"""Per-tenant token-budget enforcement (token-bucket).

A tenant gets ``tokens_per_minute`` sustained throughput plus a ``burst`` buffer.
Each request debits ``max_tokens`` up front (a conservative reservation; a real
deployment reconciles with the model's actual usage on the response). The bucket
refills continuously based on elapsed wall-clock time, so there is no coarse
per-minute reset edge that a caller could game.

The local implementation keeps buckets in a dict guarded by an asyncio lock. The
prod profile swaps in a Redis Lua-script limiter behind the same ``try_consume``
interface (atomic across replicas). A ``clock`` is injected so tests can advance
time deterministically instead of sleeping.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass


@dataclass
class _Bucket:
    tokens: float
    last_refill: float


class TokenBudgetLimiter:
    def __init__(
        self,
        tokens_per_minute: int,
        burst: int,
        clock=time.monotonic,
    ) -> None:
        self._rate_per_sec = tokens_per_minute / 60.0
        self._capacity = float(tokens_per_minute + burst)
        self._clock = clock
        self._buckets: dict[str, _Bucket] = {}
        self._lock = asyncio.Lock()

    def _refill(self, bucket: _Bucket, now: float) -> None:
        elapsed = now - bucket.last_refill
        if elapsed <= 0:
            return
        bucket.tokens = min(self._capacity, bucket.tokens + elapsed * self._rate_per_sec)
        bucket.last_refill = now

    async def try_consume(self, tenant: str, amount: int) -> bool:
        """Reserve ``amount`` tokens for ``tenant``. Returns False if over budget."""
        async with self._lock:
            now = self._clock()
            bucket = self._buckets.get(tenant)
            if bucket is None:
                bucket = _Bucket(tokens=self._capacity, last_refill=now)
                self._buckets[tenant] = bucket
            self._refill(bucket, now)
            if bucket.tokens >= amount:
                bucket.tokens -= amount
                return True
            return False

    async def remaining(self, tenant: str) -> float:
        async with self._lock:
            bucket = self._buckets.get(tenant)
            if bucket is None:
                return self._capacity
            self._refill(bucket, self._clock())
            return bucket.tokens
