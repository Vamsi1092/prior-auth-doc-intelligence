# Prior Authorization Documentation Intelligence

Portfolio MVP: checks a synthetic knee-MRI prior-authorization packet against a versioned, human-confirmed policy, cites exact evidence for every finding, pauses for human review, and exports a reproducible report.

- Requirements: `docs/PRD.md` (FR-xx IDs). Design and milestones: `docs/TECHNICAL_PLAN.md`. Read the relevant section before working on a feature; don't load them wholesale.
- All decisions D1–D9 in the plan are approved (2026-12-17). Build only P0; P1/P2 features stay out.

## Hard rules (never break these)

1. **Synthetic data only.** No real patient data anywhere: fixtures, tests, prompts, logs, LLM calls. Patient refs start with `SYN-`.
2. **The LLM only reads.** It returns structured facts with a segment ID and verbatim quote. It never decides requirement status, never produces character offsets, never sees the policy rules.
3. **Python judges.** Citations are verified and offsets computed in `evidence/validate.py`; statuses come from the deterministic rule engine in `domain/rules.py`. No `eval`, no expression strings in policy config.
4. **Never overwrite history.** Original findings, segments, run manifests, report snapshots are immutable; review actions are append-only. New evidence = new run.
5. **No cross-case links.** Enforced by composite foreign keys; never weaken them.
6. **Uncertainty is explicit.** Unknown stays `unknown`; ambiguous dates never pass thresholds; unreadable documents turn gaps into `needs_review`. Never infer a duration from the time between two notes.
7. **Graph nodes are idempotent** (LangGraph may re-run them). `interrupt()` is the first statement of its own node, never inside try/except.
8. **No secrets or document text in logs or commits.** Logs carry IDs, hashes, codes.
9. **No vector DB, no agents, no Redis/Celery** unless a concrete measured need appears and the user agrees.

## Stack (see plan §9.2 for versions)

Python 3.13 via uv · FastAPI + Pydantic v2 · SQLAlchemy 2.1 (sync) + Alembic + psycopg 3 · PostgreSQL 18 (Docker) · LangGraph + `PostgresSaver` (checkpoints in the `langgraph` schema) · official `anthropic` SDK behind our `FactExtractor` interface (`claude-opus-5-5`) · PyMuPDF (`import pymupdf`, never `fitz`) · React (Vite, TypeScript, Tailwind, shadcn/ui, TanStack Query; talks to the API over HTTP only) · Jinja2 · structlog · pytest + hypothesis · ruff + mypy.

## Layout and dependency rules

`src/priorauth/` — `domain/` is pure (no I/O, no DB); `documents/`, `evidence/`, `llm/` depend only on `domain/`; `services/` own transactions; `graph/` nodes and `api/` routes stay thin and call services. `web/` talks to the API over HTTP only. `eval/` reuses the pure functions without a DB.

## Commands (Windows / PowerShell; `python` on PATH is a Store stub — always use `uv run`)

```powershell
uv sync --all-groups
docker compose up -d db
uv run alembic upgrade head
uv run uvicorn priorauth.api.main:app --reload --host 127.0.0.1 --port 8000
uv run python -m priorauth.worker
cd web; npm run dev                  # http://127.0.0.1:5173
uv run pytest -m "not integration"   # fast
uv run pytest                        # needs db
uv run ruff check . ; uv run mypy src
```

## Working agreements

- The user prefers that Claude builds; the user asks when something is unclear. Keep end-of-task summaries short: what changed, how it was verified.
- Work milestone by milestone (plan §7). A milestone is done only when its acceptance criteria and tests pass.
- Tests never call paid APIs: use demo mode or recorded cassettes. Ask before any live LLM run that costs money.
- Ask before adding dependencies, running migrations, committing, or pushing.
- LangGraph/LangChain/PyMuPDF APIs change often: check the installed version or official docs instead of memory.
