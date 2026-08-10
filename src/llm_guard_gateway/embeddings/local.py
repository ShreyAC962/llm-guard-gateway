"""Embedding providers.

``LocalHashingEmbedding`` is a deterministic, offline embedder: it hashes word and
character n-grams into a fixed-width feature space and returns the raw term
frequencies. It needs no network and no API key, which is exactly what makes the
test-suite and the benchmark reproducible on any machine.

It returns *unnormalized* counts on purpose: magnitude carries information about
prompt length. Callers that compare vectors are responsible for normalizing (see
``cache/vector_store.py``). The production embedder ``AzureOpenAIEmbedding`` returns
model embeddings from ``text-embedding-3-small`` behind the identical interface.
"""

from __future__ import annotations

import hashlib
import re
from typing import Protocol

import numpy as np

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class EmbeddingService(Protocol):
    dim: int

    def embed(self, text: str) -> np.ndarray: ...


class LocalHashingEmbedding:
    """Hashed bag-of-ngrams embedder. Deterministic and dependency-free."""

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim

    def _features(self, text: str) -> list[str]:
        tokens = _TOKEN_RE.findall(text.lower())
        feats: list[str] = list(tokens)
        # word bigrams add a little order sensitivity
        feats += [f"{a}_{b}" for a, b in zip(tokens, tokens[1:], strict=False)]
        return feats

    def embed(self, text: str) -> np.ndarray:
        vec = np.zeros(self.dim, dtype=np.float32)
        for feat in self._features(text):
            h = int(hashlib.md5(feat.encode()).hexdigest(), 16)
            idx = h % self.dim
            sign = 1.0 if (h >> 8) & 1 else -1.0
            vec[idx] += sign
        return vec


class AzureOpenAIEmbedding:
    """Production embedder backed by Azure OpenAI. Imported lazily; only wired in the
    ``prod`` profile so the local build has zero cloud dependencies."""

    def __init__(self, deployment: str, dim: int = 1536) -> None:
        self.dim = dim
        self._deployment = deployment

    def embed(self, text: str) -> np.ndarray:  # pragma: no cover - requires Azure creds
        from openai import AzureOpenAI  # imported here so local profile never needs it

        client = AzureOpenAI()
        resp = client.embeddings.create(model=self._deployment, input=text)
        return np.asarray(resp.data[0].embedding, dtype=np.float32)
