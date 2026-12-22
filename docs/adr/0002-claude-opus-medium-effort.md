# 0002. Anthropic `claude-opus-5-5` at effort `medium`

- **Status:** Accepted (2026-12-17, plan decision D2)

## Context

Fact extraction needs reliable verbatim quotes and schema adherence on messy clinical-style text. Cost matters for a portfolio project, but evaluation runs are small (a handful of synthetic packets).

## Decision

Use Anthropic `claude-opus-5-5` with effort `medium` (`LLM_MODEL`, `LLM_EFFORT` in `config.py`). Whether to also test Sonnet 5.5 or Haiku 5.5 for cost is the user's call after the dev-split results.

## Consequences

- Best available extraction quality at a moderate token budget; the estimated cassette recording costs about $0.50–0.60.
- Requires Claude Console credentials only for live runs; demo mode and replay need none.
- Model and effort are settings, so a cheaper-model comparison needs no code change, only a new cassette set (the cache key includes model and effort).
