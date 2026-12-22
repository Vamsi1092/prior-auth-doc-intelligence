# 0009. LangGraph checkpoints in a `langgraph` schema, with resume guards

- **Status:** Accepted (2026-12-17, plan §4.8/§5.9; spike findings 2026-12-22)

## Context

The run must pause for human review indefinitely and survive restarts. LangGraph's `PostgresSaver` provides durable checkpoints and `interrupt()`, but several behaviours were undocumented: table placement in a custom schema, repeated `.setup()`, and resuming a thread that is not paused.

## Decision

- Checkpoints live in the `langgraph` schema (created by migration 0001 and `init.sql`), reached through `search_path=langgraph`; Alembic excludes that schema.
- Synchronous `PostgresSaver` (`autocommit=True`, `dict_row`), `durability="sync"`, `version="v2"`; `thread_id = run_id`.
- Spike (LangGraph 1.3.4, checkpoint-postgres 3.3.0) results and the guards they led to:
  - `.setup()` is safe to repeat sequentially, not concurrently → run under an advisory lock.
  - Resuming a finished thread is a silent no-op, and resuming an unknown thread silently starts a new run → resume only an `awaiting_review` run whose checkpoint `next == ("await_review",)`; otherwise `RESUME_INCOMPATIBLE`.
  - `invoke(None)` after a crash re-runs only the failed node → used for crash continuation.
- Before any continuation, the checkpoint's `pipeline_version` and `policy_config_hash` must match the run (`CHECKPOINT_INCOMPATIBLE`).

## Consequences

- A paused run costs nothing; the pause lives in Postgres.
- Every node must be idempotent; `interrupt()` is the first statement of its own node.
- Library upgrades must re-verify the spike findings.
