import pytest

from llm_guard_gateway.mcp_server import McpGateway


@pytest.fixture
def mcp():
    return McpGateway()


@pytest.mark.asyncio
async def test_initialize(mcp):
    resp = await mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert resp["result"]["protocolVersion"] == "2024-11-05"


@pytest.mark.asyncio
async def test_tools_list_exposes_guard_prompt(mcp):
    resp = await mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = [t["name"] for t in resp["result"]["tools"]]
    assert names == ["guard_prompt"]


@pytest.mark.asyncio
async def test_tools_call_runs_pipeline(mcp):
    resp = await mcp.handle(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "guard_prompt", "arguments": {"tenant": "t", "prompt": "hello world"}},
        }
    )
    assert resp["result"]["isError"] is False
    assert "completion" in resp["result"]["content"][0]["text"]


@pytest.mark.asyncio
async def test_unknown_tool_errors(mcp):
    resp = await mcp.handle(
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "nope"}}
    )
    assert resp["error"]["code"] == -32601


@pytest.mark.asyncio
async def test_unknown_method_errors(mcp):
    resp = await mcp.handle({"jsonrpc": "2.0", "id": 5, "method": "bogus"})
    assert resp["error"]["code"] == -32601
