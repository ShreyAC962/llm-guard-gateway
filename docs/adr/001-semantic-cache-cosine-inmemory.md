# ADR-001: Semantic cache with cosine similarity over an exact in-memory scan, pgvector as the scale-out path

## Context

The gateway's economic value comes from not calling the model when a semantically equivalent prompt was already answered. Enterprise prompt traffic has a long tail of near-duplicates ("summarize this", "please summarize this"). An exact string cache misses almost all of them. We need a similarity lookup on every request, on the hot path, with a strict latency budget: the guard logic must stay far below the cost of the model call it may replace.

## Options considered

1. Exact-match cache keyed on a prompt hash (Redis GET). Fast, but hit rate collapses to exact repeats only.
2. Approximate nearest neighbour index in-process (FAISS, hnswlib). Fast lookups, but adds a native dependency, an index build/refresh lifecycle, and approximate results that make the 0.92 threshold fuzzy.
3. Brute-force exact cosine scan over a NumPy matrix, FIFO-bounded at 10k entries, with pgvector (IVFFlat) as the swap-in adapter when the working set outgrows one process.

## Decision

Option 3. At the bounded working-set size, a single vectorized matrix-vector product is one BLAS call: exact, dependency-free, and microseconds at 10k x 256. The store sits behind a small interface (`add`, `search`), so the pgvector adapter replaces it in the prod profile without touching call sites.

Similarity is cosine on L2-normalized vectors, not raw dot product. The embedder returns unnormalized counts, where magnitude tracks prompt length; cosine makes the 0.92 threshold scale-invariant and bounded in [-1, 1]. ADR written after this exact property caused a real bug (see the war story in the README).

## Consequences

- Positive: exact results make the similarity threshold interpretable and testable; zero native deps; trivially reproducible benchmarks.
- Negative: O(n) per lookup. Acceptable to ~100k entries; beyond that the pgvector IVFFlat adapter is the documented path, trading exactness for an approximate index that holds latency flat.
- Negative: FIFO eviction is crude. An LRU or hit-count-weighted eviction is future work if hit-rate telemetry shows churn on hot entries.
