# 0004. Synchronous Python 3.13, PostgreSQL 18, Postgres on host port 5433

- **Status:** Accepted (2026-12-17, plan decision D4; port deviation recorded 2026-12-17)

## Context

The workload is a few runs at a time, dominated by one LLM call per packet. Async adds complexity to SQLAlchemy, LangGraph and debugging on Windows with no throughput benefit at this scale. The development machine already runs a native PostgreSQL on port 5432.

## Decision

- Python 3.13 managed by `uv`; synchronous SQLAlchemy 2.1, psycopg 3 and LangGraph; FastAPI endpoints are plain `def`.
- PostgreSQL 18 in Docker; Python runs locally through `uv` for fast reloads. The full stack is still one `docker compose` command.
- The container publishes on **host port 5433** (configurable through `POSTGRES_HOST_PORT`), bound to 127.0.0.1. CI uses the same port.

## Consequences

- Simple stack traces and debugging; one database driver (psycopg 3) shared by SQLAlchemy and the LangGraph checkpointer.
- Scaling to many concurrent runs would mean more worker processes, not async code.
- Every default URL in `config.py`, `.env.example` and CI uses 5433, which differs from the plan's original 5432.
