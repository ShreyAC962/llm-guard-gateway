from llm_guard_gateway.telemetry import Metrics


def test_counters_and_hit_rate():
    m = Metrics()
    m.record(cache_hit=False, blocked_injection=False, blocked_budget=False, llm_called=True, latency_ms=5)
    m.record(cache_hit=True, blocked_injection=False, blocked_budget=False, llm_called=False, latency_ms=1)
    m.record(cache_hit=False, blocked_injection=True, blocked_budget=False, llm_called=False, latency_ms=1)
    assert m.requests_total == 3
    assert m.cache_hits_total == 1
    assert m.blocked_injection_total == 1
    # served = 3 - 1 blocked = 2, hits = 1 -> 0.5
    assert m.cache_hit_rate() == 0.5


def test_hit_rate_empty_is_zero():
    assert Metrics().cache_hit_rate() == 0.0


def test_render_prometheus_has_counters():
    out = Metrics().render_prometheus()
    assert "llmguard_requests_total" in out
    assert "llmguard_cache_hits_total" in out
