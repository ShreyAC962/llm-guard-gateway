"""Vector store for the semantic cache.

``InMemoryVectorStore`` keeps embeddings in a single NumPy matrix and does a brute
force nearest-neighbour search. For the cache working-set sizes we target (tens of
thousands of entries) a vectorized similarity scan is faster than standing up an ANN
index, and it is exact. The prod profile swaps in ``PgVectorStore`` (Postgres +
pgvector, IVFFlat index) behind the same interface once the working set outgrows
memory.

Similarity is *cosine*, computed on L2-normalized vectors. Vectors are normalized on
insert so the search reduces to a single matrix-vector dot product against the query
unit vector. This matters: the embedder returns unnormalized counts, so comparing by
raw dot product would let vector magnitude (prompt length) dominate similarity.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

_EPS = 1e-12


def _normalize(vector: np.ndarray) -> np.ndarray:
    v = vector.astype(np.float32)
    norm = float(np.linalg.norm(v))
    if norm < _EPS:
        return v
    return v / norm


@dataclass
class Match:
    key: str
    payload: str
    score: float


class InMemoryVectorStore:
    def __init__(self, dim: int, max_entries: int = 10_000) -> None:
        self._dim = dim
        self._max = max_entries
        self._matrix = np.zeros((0, dim), dtype=np.float32)  # rows are unit vectors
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
        self._matrix = np.vstack([self._matrix, _normalize(vector)])
        self._keys.append(key)
        self._payloads.append(payload)

    def search(self, vector: np.ndarray) -> Match | None:
        if len(self._keys) == 0:
            return None
        # Both sides are unit vectors, so the dot product is the cosine similarity.
        scores = self._matrix @ _normalize(vector)
        best = int(np.argmax(scores))
        return Match(key=self._keys[best], payload=self._payloads[best], score=float(scores[best]))
