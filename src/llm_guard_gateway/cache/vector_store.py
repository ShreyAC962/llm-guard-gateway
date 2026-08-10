"""Vector store for the semantic cache.

``InMemoryVectorStore`` keeps embeddings in a single NumPy matrix and does a brute
force nearest-neighbour search. For the cache working-set sizes we target (tens of
thousands of entries) a vectorized dot product is faster than standing up an ANN
index, and it is exact. The prod profile swaps in ``PgVectorStore`` (Postgres +
pgvector, IVFFlat index) behind the same interface once the working set outgrows
memory.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Match:
    key: str
    payload: str
    score: float


class InMemoryVectorStore:
    def __init__(self, dim: int, max_entries: int = 10_000) -> None:
        self._dim = dim
        self._max = max_entries
        self._matrix = np.zeros((0, dim), dtype=np.float32)
        self._keys: list[str] = []
        self._payloads: list[str] = []

    def __len__(self) -> int:
        return len(self._keys)

    def add(self, key: str, vector: np.ndarray, payload: str) -> None:
        if len(self._keys) >= self._max:
            # simple FIFO eviction
            self._matrix = self._matrix[1:]
            self._keys.pop(0)
            self._payloads.pop(0)
        self._matrix = np.vstack([self._matrix, vector.astype(np.float32)])
        self._keys.append(key)
        self._payloads.append(payload)

    def search(self, vector: np.ndarray) -> Match | None:
        if len(self._keys) == 0:
            return None
        scores = self._matrix @ vector
        best = int(np.argmax(scores))
        return Match(key=self._keys[best], payload=self._payloads[best], score=float(scores[best]))
