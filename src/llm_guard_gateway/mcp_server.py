"""Model Context Protocol (MCP) exposure.

The gateway's guard capability is exposed as an MCP tool named ``guard_prompt`` so an
AI agent or IDE assistant can route its own outbound model calls through the same
firewall, budget, and semantic cache, rather than calling the model provider
directly. This is the governance hook: agents get the guardrails for free by
speaking MCP.

This module implements a minimal JSON-RPC 2.0 MCP surface (``initialize``,
``tools/list``, ``tools/call``) so it runs with no extra dependency in the local
profile. A production deployment can instead mount the official ``mcp`` server SDK;
the tool schema and handler below are drop-in compatible.
"""

from __future__ import annotations

from typing import Any

from .config import get_settings
from .main import build_pipeline
from .models import GuardRequest
from .telemetry import Metrics

TOOL_SCHEMA = {
    "name": "guard_prompt",
    "description": (
        "Send a prompt through the LLM Guard Gateway: prompt-injection firewall, PII "
        "redaction, per-tenant token budget, and semantic response cache. Returns the "
        "completion plus the governance decision."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "tenant": {"type": "string", "description": "Calling tenant / API key id"},
            "prompt": {"type": "string"},
            "max_tokens": {"type": "integer", "default": 256},
        },
        "required": ["tenant", "prompt"],
    },
}


class McpGateway:
    """In-process MCP handler. One shared pipeline across tool calls."""

    def __init__(self) -> None:
        settings = get_settings()
        self._pipeline = build_pipeline(settings, Metrics())

    async def handle(self, message: dict[str, Any]) -> dict[str, Any]:
        method = message.get("method")
        msg_id = message.get("id")

        if method == "initialize":
            return _ok(msg_id, {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}})
        if method == "tools/list":
            return _ok(msg_id, {"tools": [TOOL_SCHEMA]})
        if method == "tools/call":
            params = message.get("params", {})
            if params.get("name") != "guard_prompt":
                return _err(msg_id, -32601, f"unknown tool {params.get('name')!r}")
            args = params.get("arguments", {})
            req = GuardRequest(**args)
            resp = await self._pipeline.handle(req)
            return _ok(
                msg_id,
                {"content": [{"type": "text", "text": resp.model_dump_json()}], "isError": False},
            )
        return _err(msg_id, -32601, f"unknown method {method!r}")


def _ok(msg_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _err(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}
