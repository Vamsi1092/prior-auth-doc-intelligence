# Session context: handoff (2026-12-17)

Read this first when continuing on another machine. It summarizes the first Claude Code session for this project. Claude's local memory notes don't travel with the folder, so everything that matters is copied here.

## Project in one paragraph

**Prior Authorization Documentation Intelligence** is a portfolio MVP and a public GitHub project. It checks a *synthetic* knee-MRI prior-authorization packet against a versioned, human-confirmed policy. Every finding cites exact evidence, the run pauses for human review, and the result is a reproducible report.
- The LLM only extracts facts with verbatim quotes.
- Python verifies the citations and applies the policy rules.
- A human makes the final decision.

## Where things are

| File | What it is |
|---|---|
| `Prior_Authorization_PRD.docx` | The original PRD (v1.0) |
| `docs/PRD.md` | Markdown copy of the PRD (formatting-only conversion) |
| `docs/TECHNICAL_PLAN.md` | The full approved P0 technical plan: architecture, database, workflow, milestones M0–M8, evaluation, environment, decisions |
| `CLAUDE.md` | Instructions Claude Code loads every session: hard rules, stack, commands, working agreements |
| `.claude/settings.json` | Project permissions (Balanced) plus the ruff auto-format hook |
| `.claude/hooks/format-python.ps1` | The hook script. It skips silently until `.venv` with ruff exists |
| `.gitignore`, `.gitattributes` | Keep secrets, data and caches out of git; LF line endings |

## Decisions made (all approved 2026-12-17)

**Plan decisions** (details in `docs/TECHNICAL_PLAN.md` §10):
- **D1 Model integration:** our own `FactExtractor` interface, implemented with the official `anthropic` SDK, not the LangChain adapter. LangChain still comes in through LangGraph.
- **D2 Model:** `claude-opus-5-5` at effort `medium`. Testing cheaper models is the user's call after the dev-split results.
- **D3 PDF library and license:** PyMuPDF, with the repository licensed **AGPL-3.0**.
- **D4 Runtime:**
  - Python 3.13 with a synchronous stack, and PostgreSQL 18.
  - Development: Postgres runs in Docker, Python runs locally through `uv`.
- **D5 Demo mode:** fixture facts for the bundled sample cases only. Other uploads report "unsupported in demo mode".
- **D6 Status aggregation:** the ALL/ANY precedence tables in plan §5.7.
- **D7 Schema additions:** `run_events`, `review_actions.seq`, `cases.scope_status`, the `SYN-` CHECK, composite FKs and immutability triggers.
- **D8 Scope and claims:** about 80–105 hours. The review-time metric is reported as "not measured" unless volunteers join a pilot.
- **D9 Presentation:** no hosting in P0; README with GIF and video instead.

**Claude Code setup choices:**
- **Working style:** Claude builds; the user asks when something is unclear. Keep summaries short.
- **Autonomy (Balanced):**
  - Runs without asking: tests, lint, type checks, read-only git, `docker compose up -d db`.
  - Asks first: installs, migrations, commit, push, deletes.
  - Blocked: reading `.env`.
- **Hooks:** ruff auto-format only. No real-data scanner, no tests-on-stop.
- **Slash commands and subagents:** none for now; add them later when patterns repeat.

## Current status

- Git repository initialized on branch `main`. All files above are **staged but NOT committed**.
- **The commit was blocked because git has no author identity on this machine.**
  - On the new machine, set your own identity before committing. For a public repository, a GitHub noreply email is recommended:
    `git config --global user.name "..."; git config --global user.email "..."`
  - Then make the first commit. Message suggestion: "Project setup: PRD, technical plan, Claude Code config".
- **M0 (Foundation) has just started.** Python 3.13.18 was installed via `uv` on the *old* machine only.

## Next steps (M0, plan §7)

1. On the new machine:
   - check prerequisites: `git`, Docker Desktop (WSL2 backend running) and `uv`
   - run `uv python install 3.13`
   - set the git identity
   - commit
2. Create `pyproject.toml` (with dependency groups `ui` and `dev`) and `.python-version` (`3.13`). Add the dependencies at the versions in plan §9.2, then `uv sync --all-groups`.
3. Create the remaining infrastructure files:
   - `docker-compose.yml`: `postgres:18`, ports bound to 127.0.0.1, healthcheck; check the PG 18 volume path
   - `docker/postgres/init.sql`: creates `priorauth` and `priorauth_test` plus the `langgraph` schema
   - `Dockerfile`, `.dockerignore`, `.env.example`
4. Create the application skeleton:
   - `src/priorauth/{config,logging,errors}.py`
   - `api/main.py` with a `GET /health` that checks the database
   - `alembic.ini` and `migrations/env.py`
5. Add quality tooling and CI: ruff, mypy, pytest config, `.pre-commit-config.yaml`, `.github/workflows/ci.yml`, a stub `README.md`, and `LICENSE` (AGPL-3.0).
6. M0 acceptance checks:
   - `uv sync` works
   - the database container reports healthy
   - `/health` responds
   - ruff, mypy and pytest pass
   - no secrets are tracked

## Environment notes (old machine; recheck on the new one)

- **Python:** `python` on PATH was the Microsoft Store stub. Always use `uv run`.
- **Installed:** git 2.56.1, Docker 29.10.1, uv 0.13.15.
- **Not installed:** node, pandoc, java; none of them are needed.
- **Fresh releases:** `langgraph` 1.3.4 and `langgraph-checkpoint-postgres` 3.3.0 are days old. The checkpointer now depends on `meteorjson`, a Trail of Bits fork of orjson whose PyPI provenance was verified. If problems appear, pin checkpoint-postgres to 3.2.1.
- **Open items for the M4 spike** (not documented upstream):
  - PostgresSaver table names and custom schema via `search_path`
  - whether `.setup()` is safe to repeat
  - resuming twice, or resuming a run that isn't paused
