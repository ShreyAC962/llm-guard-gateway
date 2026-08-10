"""Lightweight in-process metrics.

Counters and a latency histogram exposed at ``/metrics`` in a Prometheus-friendly
text format. Kept dependency-free for the local profile; in prod the same counters
are mirrored to OpenTelemetry / Prometheus via the standard exporter.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field


@dataclass
class Metrics:
    _lock: threading.Lock = field(default_factory=threading.Lock)
    requests_total: int = 0
    cache_hits_total: int = 0
    blocked_injection_total: int = 0
    blocked_budget_total: int = 0
    llm_calls_total: int = 0
    _latencies_ms: list[float] = field(default_factory=list)

    def record(
        self,
        *,
        cache_hit: bool,
        blocked_injection: bool,
        blocked_budget: bool,
        llm_called: bool,
        latency_ms: float,
    ) -> None:
        with self._lock:
            self.requests_total += 1
            self.cache_hits_total += int(cache_hit)
            self.blocked_injection_total += int(blocked_injection)
            self.blocked_budget_total += int(blocked_budget)
            self.llm_calls_total += int(llm_called)
            self._latencies_ms.append(latency_ms)

    def cache_hit_rate(self) -> float:
        with self._lock:
            served = self.requests_total - self.blocked_injection_total - self.blocked_budget_total
            return (self.cache_hits_total / served) if served else 0.0

    def render_prometheus(self) -> str:
        with self._lock:
            lines = [
                "# TYPE llmguard_requests_total counter",
                f"llmguard_requests_total {self.requests_total}",
                "# TYPE llmguard_cache_hits_total counter",
                f"llmguard_cache_hits_total {self.cache_hits_total}",
                "# TYPE llmguard_blocked_injection_total counter",
                f"llmguard_blocked_injection_total {self.blocked_injection_total}",
                "# TYPE llmguard_blocked_budget_total counter",
                f"llmguard_blocked_budget_total {self.blocked_budget_total}",
                "# TYPE llmguard_llm_calls_total counter",
                f"llmguard_llm_calls_total {self.llm_calls_total}",
            ]
            return "\n".join(lines) + "\n"
