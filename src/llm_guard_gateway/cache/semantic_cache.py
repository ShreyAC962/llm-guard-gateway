"""Semantic response cache.

Instead of caching on an exact prompt-string key, the gateway embeds the prompt and
looks for a previously answered prompt whose embedding is within
``similarity_threshold`` cosine similarity. That collapses the long tail of
near-duplicate prompts ("summarize this", "please summarize this", "summarise it")
onto a single stored completion, so the expensive model call is skipped.

The stored key is a hash of the redacted prompt (never raw PII).
"""

from __future__ import annotations

import hashlib

from ..embeddings.local import EmbeddingService
from .vector_store import InMemoryVectorStore


class SemanticCache:
    def __init__(
        self,
        embedder: EmbeddingService,
        similarity_threshold: float,
        max_entries: int = 10_000,
    ) -> None:
        self._embedder = embedder
        self._threshold = similarity_threshold
        self._store = InMemoryVectorStore(dim=embedder.dim, max_entries=max_entries)

    @staticmethod
    def _key(prompt: str) -> str:
        return hashlib.sha256(prompt.encode()).hexdigest()[:16]

    def get(self, prompt: str) -> str | None:
        vec = self._embedder.embed(prompt)
        match = self._store.search(vec)
        if match is None:
            return None
        if match.score >= self._threshold:
            return match.payload
        return None

    def put(self, prompt: str, completion: str) -> None:
        vec = self._embedder.embed(prompt)
        self._store.add(self._key(prompt), vec, completion)

    def __len__(self) -> int:
        return len(self._store)
