"""Model clients behind a single interface.

``DeterministicStubLLM`` produces a stable, prompt-derived completion with a small
simulated compute delay. It lets the whole gateway run and be load-tested offline
with reproducible outputs, so a cache hit can be verified byte-for-byte against the
original miss. ``AzureOpenAIChat`` is the production client; it is imported lazily
and only constructed in the ``prod`` profile.
"""

from __future__ import annotations

import asyncio
import hashlib
from typing import Protocol


class LLMClient(Protocol):
    async def complete(self, prompt: str, max_tokens: int) -> str: ...


class DeterministicStubLLM:
    """Offline stand-in for a model provider.

    ``simulated_latency_s`` models the dominant cost the cache exists to avoid: a
    real model call is far slower than the gateway's own logic, which is the whole
    economic argument for the semantic cache.
    """

    def __init__(self, simulated_latency_s: float = 0.04) -> None:
        self._latency = simulated_latency_s

    async def complete(self, prompt: str, max_tokens: int) -> str:
        if self._latency:
            await asyncio.sleep(self._latency)
        digest = hashlib.sha256(prompt.encode()).hexdigest()[:12]
        return f"stub-completion:{digest} (max_tokens={max_tokens})"


class AzureOpenAIChat:
    """Production chat client backed by Azure OpenAI."""

    def __init__(self, deployment: str) -> None:
        self._deployment = deployment

    async def complete(self, prompt: str, max_tokens: int) -> str:  # pragma: no cover
        from openai import AsyncAzureOpenAI

        client = AsyncAzureOpenAI()
        resp = await client.chat.completions.create(
            model=self._deployment,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=max_tokens,
        )
        return resp.choices[0].message.content or ""
