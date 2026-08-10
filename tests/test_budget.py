import pytest

from llm_guard_gateway.guards.budget import TokenBudgetLimiter


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def advance(self, secs):
        self.t += secs


@pytest.mark.asyncio
async def test_burst_then_block():
    clk = FakeClock()
    # 60 tokens/min = 1 token/sec, burst 0 -> capacity 60
    lim = TokenBudgetLimiter(tokens_per_minute=60, burst=0, clock=clk)
    assert await lim.try_consume("t", 60) is True
    assert await lim.try_consume("t", 1) is False  # bucket empty


@pytest.mark.asyncio
async def test_refill_over_time():
    clk = FakeClock()
    lim = TokenBudgetLimiter(tokens_per_minute=60, burst=0, clock=clk)
    assert await lim.try_consume("t", 60) is True
    clk.advance(10)  # 10 seconds -> 10 tokens back
    assert await lim.try_consume("t", 10) is True
    assert await lim.try_consume("t", 1) is False


@pytest.mark.asyncio
async def test_tenants_are_isolated():
    clk = FakeClock()
    lim = TokenBudgetLimiter(tokens_per_minute=60, burst=0, clock=clk)
    assert await lim.try_consume("a", 60) is True
    assert await lim.try_consume("b", 60) is True  # b has its own bucket


@pytest.mark.asyncio
async def test_remaining_reports_capacity():
    clk = FakeClock()
    lim = TokenBudgetLimiter(tokens_per_minute=60, burst=40, clock=clk)
    assert await lim.remaining("new-tenant") == 100.0
    await lim.try_consume("new-tenant", 100)
    assert await lim.remaining("new-tenant") == 0.0
