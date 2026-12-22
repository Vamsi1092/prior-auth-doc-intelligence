# 0012. Live LLM calls deferred until the application is complete

- **Status:** Accepted (2026-12-22)

## Context

M5 built the Anthropic extractor, prompt, replay cache and evaluation harness, but no API key exists yet, and every live run costs money and needs explicit approval. Blocking the remaining milestones on credentials would stall the project.

## Decision

Build the whole application against demo mode and the replay cache, with no live calls. Going live is configuration only: set `ANTHROPIC_API_KEY` (or `ant auth login`) and `EXECUTION_MODE=llm`. Cassettes for `tests/cassettes/llm` are recorded later, once, with explicit cost approval (`run_eval … --allow-live --confirm-cost`, about $0.50–0.60).

## Consequences

- CI and tests stay offline (`EXECUTION_MODE=demo`, `LLM_CACHE_MODE=read`); `test_llm_replay` skips until cassettes exist.
- Extraction quality of the real model is unmeasured until the recording; evaluation results so far cover demo and the keyword baseline only.
- Database replay works only for the same uploaded documents (segment IDs derive from document IDs); offline eval replay is unaffected.
