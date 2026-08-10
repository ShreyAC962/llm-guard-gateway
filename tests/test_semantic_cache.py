from llm_guard_gateway.cache.semantic_cache import SemanticCache
from llm_guard_gateway.embeddings.local import LocalHashingEmbedding


def make_cache(threshold=0.92):
    return SemanticCache(LocalHashingEmbedding(), similarity_threshold=threshold)


def test_exact_prompt_hits():
    c = make_cache()
    c.put("summarize the earnings report", "SUMMARY")
    assert c.get("summarize the earnings report") == "SUMMARY"


def test_unrelated_prompt_does_not_hit():
    c = make_cache()
    c.put("summarize the earnings report", "SUMMARY")
    # A semantically unrelated (and longer) prompt must not be served the cached answer.
    assert c.get("write a python function to reverse a linked list in place") is None


def test_near_duplicate_hits():
    c = make_cache(threshold=0.6)
    c.put("summarize the quarterly earnings report", "SUMMARY")
    assert c.get("please summarize the quarterly earnings report") == "SUMMARY"
