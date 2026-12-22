# Architecture decision records

Short records of the decisions that shape this project: why, and what it costs. Format: Status / Context / Decision / Consequences. The overview is in [`../architecture.md`](../architecture.md); the full reasoning in [`../TECHNICAL_PLAN.md`](../TECHNICAL_PLAN.md) §10.

| # | Decision | Status |
|---|---|---|
| [0001](0001-own-factextractor-interface.md) | Our own `FactExtractor` interface over the LangChain model adapter | Accepted (D1) |
| [0002](0002-claude-opus-medium-effort.md) | Anthropic `claude-opus-5-5` at effort `medium` | Accepted (D2) |
| [0003](0003-pymupdf-and-agpl.md) | PyMuPDF, with the repository licensed AGPL-3.0 | Accepted (D3) |
| [0004](0004-sync-python-postgres-runtime.md) | Synchronous Python 3.13, PostgreSQL 18, host port 5433 | Accepted (D4) |
| [0005](0005-demo-mode-fixture-facts.md) | Demo mode with fixture facts for the bundled cases | Accepted (D5) |
| [0006](0006-deterministic-rule-engine.md) | Deterministic rule engine with ALL/ANY precedence | Accepted (D6) |
| [0007](0007-db-enforced-isolation-and-immutability.md) | Database-enforced case isolation and immutability | Accepted (D7) |
| [0008](0008-postgres-job-queue.md) | A Postgres job queue instead of Redis/Celery | Accepted |
| [0009](0009-langgraph-checkpointer-and-resume-guards.md) | LangGraph checkpoints in a `langgraph` schema, with resume guards | Accepted |
| [0010](0010-reproducible-report-hashes.md) | Reports contain only immutable fields, so their hashes reproduce | Accepted |
| [0011](0011-open-items-count-leaves.md) | Open items count leaf requirements only | Accepted |
| [0012](0012-live-llm-deferred.md) | Live LLM calls deferred until the application is complete | Accepted |
| [0013](0013-react-frontend-replaces-streamlit.md) | A React frontend replaces the Streamlit UI | Accepted |

Plan decisions D8 (scope and honest claims) and D9 (no hosting in P0; README, diagrams and ADRs instead) are project-management choices and live in the plan.

To add one: copy the format, take the next number, keep it under a page, and never rewrite an accepted ADR. Supersede it with a new one instead.
