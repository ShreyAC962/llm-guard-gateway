"""Guardrail pipeline: the orchestration that ties the guards, cache, and model
client together in a fixed, auditable order.

Order and rationale:

1. Injection firewall first. A malicious prompt is rejected before it can consume a
   tenant's token budget or pollute the cache. This is the cheapest possible reject.
2. Token-budget reservation. Legitimate but over-quota traffic is shed here, before
   any embedding or model work.
3. PII redaction. The prompt is sanitized before it is used as a cache key, sent to
   the model, or written to the audit log.
4. Semantic cache lookup. A hit returns immediately and never calls the model.
5. Model call on miss, then cache write.
6. Audit event, always.
"""

from __future__ import annotations

import time

from .audit.sink import AuditSink
from .cache.semantic_cache import SemanticCache
from .guards.budget import TokenBudgetLimiter
from .guards.injection import InjectionDetector
from .guards.pii import redact
from .llm.client import LLMClient
from .logging_config import get_logger
from .models import Decision, GuardRequest, GuardResponse
from .telemetry import Metrics

_log = get_logger("pipeline")


class UpstreamModelError(Exception):
    """Raised when the model provider fails after guards passed. The API layer maps
    this to a 502 so callers can distinguish provider outage from gateway rejection."""


class GuardPipeline:
    def __init__(
        self,
        *,
        injection: InjectionDetector,
        budget: TokenBudgetLimiter,
        cache: SemanticCache | None,
        llm: LLMClient,
        audit: AuditSink,
        metrics: Metrics,
    ) -> None:
        self._injection = injection
        self._budget = budget
        self._cache = cache
        self._llm = llm
        self._audit = audit
        self._metrics = metrics

    async def handle(self, req: GuardRequest) -> GuardResponse:
        start = time.perf_counter()

        # 1. Injection firewall
        inj = self._injection.score(req.prompt)
        if inj.score >= self._injection.block_threshold:
            resp = GuardResponse(
                decision=Decision.BLOCKED_INJECTION,
                injection_score=inj.score,
                reason=f"injection signals: {', '.join(inj.matched)}",
                latency_ms=self._elapsed_ms(start),
            )
            await self._finish(req, resp, inj_matched=inj.matched, llm_called=False)
            return resp

        # 2. Token-budget reservation
        allowed = await self._budget.try_consume(req.tenant, req.max_tokens)
        if not allowed:
            resp = GuardResponse(
                decision=Decision.BLOCKED_BUDGET,
                injection_score=inj.score,
                reason="tenant token budget exhausted",
                latency_ms=self._elapsed_ms(start),
            )
            await self._finish(req, resp, inj_matched=inj.matched, llm_called=False)
            return resp

        # 3. PII redaction (applied to everything that leaves the trust boundary)
        red = redact(req.prompt)
        safe_prompt = red.text

        # 4. Semantic cache
        cache_hit = False
        completion: str | None = None
        if self._cache is not None:
            completion = self._cache.get(safe_prompt)
            cache_hit = completion is not None

        # 5. Model call on miss
        llm_called = False
        if completion is None:
            try:
                completion = await self._llm.complete(safe_prompt, req.max_tokens)
            except Exception as exc:
                _log.error("llm_upstream_failure", tenant=req.tenant, error=str(exc))
                raise UpstreamModelError(str(exc)) from exc
            llm_called = True
            if self._cache is not None:
                self._cache.put(safe_prompt, completion)

        resp = GuardResponse(
            decision=Decision.ALLOWED,
            completion=completion,
            cache_hit=cache_hit,
            injection_score=inj.score,
            pii_redacted=red.redacted,
            tokens_charged=req.max_tokens,
            latency_ms=self._elapsed_ms(start),
        )
        await self._finish(req, resp, inj_matched=inj.matched, llm_called=llm_called, red=red)
        return resp

    async def _finish(self, req, resp, *, inj_matched, llm_called, red=None) -> None:
        self._metrics.record(
            cache_hit=resp.cache_hit,
            blocked_injection=resp.decision == Decision.BLOCKED_INJECTION,
            blocked_budget=resp.decision == Decision.BLOCKED_BUDGET,
            llm_called=llm_called,
            latency_ms=resp.latency_ms,
        )
        await self._audit.emit(
            {
                "tenant": req.tenant,
                "decision": resp.decision.value,
                "cache_hit": resp.cache_hit,
                "injection_score": resp.injection_score,
                "injection_signals": list(inj_matched),
                "pii_redacted": resp.pii_redacted,
                "pii_counts": (red.counts if red else {}),
                "tokens_charged": resp.tokens_charged,
                "latency_ms": resp.latency_ms,
            }
        )

    @staticmethod
    def _elapsed_ms(start: float) -> float:
        return round((time.perf_counter() - start) * 1000.0, 3)
