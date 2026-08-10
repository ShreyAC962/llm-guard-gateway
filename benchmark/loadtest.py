"""Closed-loop async load generator for the LLM Guard Gateway.

Runs a fixed number of requests at each of several concurrency levels against a
running gateway and records latency percentiles, throughput, and the semantic-cache
hit rate. The workload deliberately mixes repeated prompts (cache-hittable) with
unique prompts so the cache effect is measured, not assumed.

Usage:
    python benchmark/loadtest.py --url http://localhost:8080 \
        --requests 4000 --concurrency 10 25 50 100 --duplicate-ratio 0.7

Results are written to benchmark/results/latency.json.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import time
from pathlib import Path

import httpx

# A small pool of "template" prompts. With duplicate_ratio we resend a template
# (cacheable) vs. generate a unique prompt (forces a model call).
_TEMPLATES = [
    "summarize the quarterly earnings report in three bullet points",
    "explain the difference between optimistic and pessimistic locking",
    "write a regex that validates an rfc 5322 email address",
    "what are the tradeoffs of kafka log compaction",
    "describe the saga pattern for distributed transactions",
    "how does a token bucket rate limiter work",
]


def _make_prompt(rng: random.Random, duplicate_ratio: float, counter: int) -> str:
    if rng.random() < duplicate_ratio:
        return rng.choice(_TEMPLATES)
    return f"generate unit tests for service module number {counter} with edge cases"


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * (pct / 100.0)
    lo = int(k)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)


async def _worker(client, url, queue, latencies, outcomes):
    while True:
        item = await queue.get()
        if item is None:
            queue.task_done()
            return
        prompt = item
        start = time.perf_counter()
        try:
            r = await client.post(
                f"{url}/v1/guard",
                json={"tenant": "bench", "prompt": prompt, "max_tokens": 128},
            )
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            body = r.json()
            latencies.append(elapsed_ms)
            outcomes.append(bool(body.get("cache_hit")))
        except Exception:
            outcomes.append(None)
        finally:
            queue.task_done()


async def run_level(url: str, requests: int, concurrency: int, duplicate_ratio: int, seed: int):
    rng = random.Random(seed)
    prompts = [_make_prompt(rng, duplicate_ratio, i) for i in range(requests)]

    latencies: list[float] = []
    outcomes: list[bool | None] = []
    queue: asyncio.Queue = asyncio.Queue()
    for p in prompts:
        queue.put_nowait(p)
    for _ in range(concurrency):
        queue.put_nowait(None)

    limits = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)
    async with httpx.AsyncClient(timeout=30.0, limits=limits) as client:
        wall_start = time.perf_counter()
        workers = [
            asyncio.create_task(_worker(client, url, queue, latencies, outcomes))
            for _ in range(concurrency)
        ]
        await queue.join()
        await asyncio.gather(*workers)
        wall = time.perf_counter() - wall_start

    ok = [o for o in outcomes if o is not None]
    hits = sum(1 for o in ok if o)
    return {
        "concurrency": concurrency,
        "requests": len(latencies),
        "errors": outcomes.count(None),
        "throughput_rps": round(len(latencies) / wall, 1) if wall else 0.0,
        "cache_hit_rate": round(hits / len(ok), 4) if ok else 0.0,
        "p50_ms": round(_percentile(latencies, 50), 2),
        "p95_ms": round(_percentile(latencies, 95), 2),
        "p99_ms": round(_percentile(latencies, 99), 2),
        "max_ms": round(max(latencies), 2) if latencies else 0.0,
    }


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8080")
    ap.add_argument("--requests", type=int, default=4000)
    ap.add_argument("--concurrency", type=int, nargs="+", default=[10, 25, 50, 100])
    ap.add_argument("--duplicate-ratio", type=float, default=0.7)
    ap.add_argument("--label", default="cache_on")
    ap.add_argument("--seed", type=int, default=1234)
    args = ap.parse_args()

    # warm-up so the first level does not eat process/JIT/connection setup cost
    async with httpx.AsyncClient(timeout=30.0) as c:
        for t in _TEMPLATES:
            await c.post(f"{args.url}/v1/guard", json={"tenant": "warm", "prompt": t})

    results = []
    for i, c in enumerate(args.concurrency):
        # Fresh seed per level so each level sees a new set of unique prompts and the
        # cache hit rate reflects the duplicate ratio rather than replayed prompts.
        res = await run_level(args.url, args.requests, c, args.duplicate_ratio, args.seed + i * 7919)
        print(json.dumps(res))
        results.append(res)

    out = Path(__file__).parent / "results" / f"latency_{args.label}.json"
    out.parent.mkdir(exist_ok=True)
    payload = {
        "label": args.label,
        "requests_per_level": args.requests,
        "duplicate_ratio": args.duplicate_ratio,
        "levels": results,
    }
    out.write_text(json.dumps(payload, indent=2))
    print(f"wrote {out}")


if __name__ == "__main__":
    asyncio.run(main())
