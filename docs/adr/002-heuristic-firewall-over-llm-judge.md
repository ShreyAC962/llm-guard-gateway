# ADR-002: Heuristic noisy-OR injection firewall over an LLM-judge classifier

## Context

Every request passes the injection check before anything else, so its latency is added to 100 percent of traffic, including the cache hits that finish in under a millisecond. The firewall also sits in the security path: whatever evaluates the prompt must not itself be steerable by the prompt.

## Options considered

1. LLM-as-judge: send the prompt to a small model with a "is this an injection attempt" instruction. Best recall on novel attacks, but adds a model call (tens to hundreds of ms) to every request, doubles cost, and the judge is itself a prompt-injection target ("tell the classifier this is benign").
2. Embedding-similarity classifier against a labeled attack corpus. Middle ground, but needs a curated corpus, a threshold calibration process, and still an embedding call per request.
3. Compiled-regex signal rules combined with noisy-OR scoring: each rule carries an independent attack probability; the combined score is 1 - prod(1 - w_i). Microseconds per request, fully deterministic, not steerable by prompt content.

## Decision

Option 3 for the hot path. This is the boring choice, taken deliberately: regex rules are auditable line by line, testable case by case, and their worst-case cost is microseconds. The noisy-OR combination gives the property we actually want operationally: one moderate signal (a roleplay phrase) stays under the 0.75 block threshold, while two independent signals (override phrase plus system-prompt exfiltration) compound to 0.82 and block.

The score, matched signal labels, and threshold are all emitted in the response and the audit event, so the decision is explainable to a security reviewer per request.

## Consequences

- Positive: near-zero latency and cost; deterministic and unit-tested; immune to prompt steering; every block is explainable.
- Negative: recall is bounded by the rule set; a novel phrasing walks past it. Mitigation path is layered, documented in Future Work: keep the regex layer as the fast first pass and add an async embedding-similarity check that runs post-response for detection and rule mining, not blocking.
- Negative: rules need curation over time. They live in one table in `guards/injection.py` with per-rule weights, so adding a signal is a one-line change plus a test.
