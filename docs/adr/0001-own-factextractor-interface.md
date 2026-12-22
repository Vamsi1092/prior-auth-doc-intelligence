# 0001. Our own `FactExtractor` interface over the LangChain model adapter

- **Status:** Accepted (2026-12-17, plan decision D1)

## Context

The PRD named a LangChain adapter (`ChatAnthropic.with_structured_output`) for extraction. The pipeline needs schema-enforced output, per-call usage and cost capture, refusal handling, a record/replay cache and batch-priced evaluation, and it needs a demo extractor that works with no provider at all. LangChain already comes into the stack through LangGraph (`langchain-core`).

## Decision

Define a small `FactExtractor` protocol (`src/priorauth/llm/base.py`). An extractor receives readable segments, each with a short marker, and returns `FactLLM`s citing a marker and a verbatim quote. Implementations: `DemoExtractor` (fixture facts) and `AnthropicExtractor` (official `anthropic` SDK), chosen by `llm/factory.py` from `EXECUTION_MODE`.

## Consequences

- Full control over structured output, usage, refusals and caching; one abstraction fewer.
- Provider and demo modes are interchangeable, which keeps tests offline.
- Swapping provider means writing one class, not adopting a framework.
- The PRD wording changes from "LangChain adapter" to "provider adapter". LangChain stays only as a LangGraph dependency.
