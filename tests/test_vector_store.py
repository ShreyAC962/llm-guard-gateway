import numpy as np
import pytest

from llm_guard_gateway.cache.vector_store import InMemoryVectorStore


def test_search_returns_cosine_similarity():
    store = InMemoryVectorStore(dim=2)
    store.add("k", np.array([3.0, 4.0], dtype=np.float32), "payload")

    same_dir = store.search(np.array([3.0, 4.0], dtype=np.float32))
    orthogonal = store.search(np.array([4.0, -3.0], dtype=np.float32))
    scaled = store.search(np.array([30.0, 40.0], dtype=np.float32))

    # Cosine is scale-invariant and bounded in [-1, 1].
    assert same_dir.score == pytest.approx(1.0, abs=1e-5)
    assert orthogonal.score == pytest.approx(0.0, abs=1e-5)
    assert scaled.score == pytest.approx(1.0, abs=1e-5)


def test_empty_store_returns_none():
    store = InMemoryVectorStore(dim=4)
    assert store.search(np.ones(4, dtype=np.float32)) is None
