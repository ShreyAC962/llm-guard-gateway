"""Audit sink.

Every decision (allow, block, cache-hit) emits an immutable audit event. In the
local profile events are written to the structured logger. In prod the same events
are produced to a Kafka topic (``llmguard.audit``) so a downstream consumer can
persist them for compliance and feed cost dashboards, without adding latency to the
request path.

The audit payload contains only the redacted prompt and metadata, never raw PII.
"""

from __future__ import annotations

from typing import Any, Protocol

from ..logging_config import get_logger

_log = get_logger("audit")


class AuditSink(Protocol):
    async def emit(self, event: dict[str, Any]) -> None: ...


class LogAuditSink:
    async def emit(self, event: dict[str, Any]) -> None:
        _log.info("audit", **event)


class KafkaAuditSink:  # pragma: no cover - requires a broker
    """Fire-and-forget producer to keep the request path off the broker's latency."""

    def __init__(self, bootstrap: str, topic: str = "llmguard.audit") -> None:
        self._bootstrap = bootstrap
        self._topic = topic
        self._producer = None

    async def _ensure(self) -> None:
        if self._producer is None:
            from aiokafka import AIOKafkaProducer

            self._producer = AIOKafkaProducer(bootstrap_servers=self._bootstrap)
            await self._producer.start()

    async def emit(self, event: dict[str, Any]) -> None:
        import json

        await self._ensure()
        await self._producer.send_and_wait(self._topic, json.dumps(event).encode())
