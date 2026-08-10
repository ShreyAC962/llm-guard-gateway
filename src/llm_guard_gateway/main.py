"""FastAPI application factory and wiring.

The ``build_pipeline`` function is the single composition root: it reads the profile
and constructs either the local (in-memory) or prod (Redis / pgvector / Kafka /
Azure) implementations behind the shared interfaces. Everything else in the codebase
depends only on the interfaces, never on a concrete adapter.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Response

from .audit.sink import LogAuditSink
from .cache.semantic_cache import SemanticCache
from .config import Settings, get_settings
from .embeddings.local import LocalHashingEmbedding
from .guards.budget import TokenBudgetLimiter
from .guards.injection import InjectionDetector
from .llm.client import DeterministicStubLLM
from .logging_config import configure_logging, get_logger
from .models import GuardRequest, GuardResponse
from .pipeline import GuardPipeline, UpstreamModelError
from .telemetry import Metrics

_log = get_logger("app")


def build_pipeline(settings: Settings, metrics: Metrics) -> GuardPipeline:
    injection = InjectionDetector(block_threshold=settings.injection_block_threshold)
    budget = TokenBudgetLimiter(
        tokens_per_minute=settings.budget_tokens_per_minute,
        burst=settings.budget_burst,
    )

    if settings.profile == "prod":  # pragma: no cover - exercised only in prod
        # Adapters imported lazily so the local build never needs their deps.
        from .embeddings.local import AzureOpenAIEmbedding
        from .llm.client import AzureOpenAIChat

        embedder = AzureOpenAIEmbedding(deployment="text-embedding-3-small")
        llm = AzureOpenAIChat(deployment="gpt-4o")
    else:
        embedder = LocalHashingEmbedding()
        llm = DeterministicStubLLM()

    cache = (
        SemanticCache(
            embedder=embedder,
            similarity_threshold=settings.cache_similarity_threshold,
            max_entries=settings.cache_max_entries,
        )
        if settings.cache_enabled
        else None
    )

    return GuardPipeline(
        injection=injection,
        budget=budget,
        cache=cache,
        llm=llm,
        audit=LogAuditSink(),
        metrics=metrics,
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging()
    metrics = Metrics()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.pipeline = build_pipeline(settings, metrics)
        app.state.metrics = metrics
        _log.info("startup", profile=settings.profile, cache_enabled=settings.cache_enabled)
        yield

    app = FastAPI(title="LLM Guard Gateway", version="0.3.0", lifespan=lifespan)

    @app.exception_handler(UpstreamModelError)
    async def upstream_error_handler(_, exc: UpstreamModelError) -> Response:
        return Response(
            content='{"detail": "model provider unavailable"}',
            status_code=502,
            media_type="application/json",
        )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "profile": settings.profile}

    @app.get("/metrics")
    async def metrics_endpoint() -> Response:
        return Response(content=metrics.render_prometheus(), media_type="text/plain")

    @app.post("/v1/guard", response_model=GuardResponse)
    async def guard(req: GuardRequest) -> GuardResponse:
        return await app.state.pipeline.handle(req)

    return app


app = create_app()
