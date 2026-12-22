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

## Progress update (2026-12-17, second machine)

- **GitHub:** personal account `Vamsi1092` (the work account was logged out). The repo-local git identity uses the noreply email `105736573+Vamsi1092@users.noreply.github.com`. First commit `872d96f` is done; nothing has been pushed and no GitHub repo exists yet.
- **M0 task 0 done:** `pyproject.toml` (runtime dependencies plus the `ui` and `dev` groups), `uv.lock`, `.python-version`, `src/priorauth/`. `uv sync --all-groups` works on Python 3.13.18.
- **M0 task 1 done:** `docker-compose.yml`, `docker/postgres/init.sql`, `.env.example`. The `db` container is healthy, and both databases have the `langgraph` schema.
- **Deviation from plan §9.3/§9.4: host port 5433, not 5432.** A native PostgreSQL on the dev machine already listens on 5432. The port is configurable through `POSTGRES_HOST_PORT`.
- **Postgres 18 volume:** verified. The image declares `/var/lib/postgresql` as its volume, with `PGDATA=/var/lib/postgresql/18/docker`.
- **M0 tasks 2–8 written and verified locally (not yet committed):**
  - app skeleton and `/health` (200 when the db is up, 503 when it is down, no credentials in the body)
  - Alembic (no revisions yet; the URL comes from settings; the `langgraph` schema is excluded)
  - 21 tests passing; ruff, format and mypy (strict) are clean
  - pre-commit config, Dockerfile (non-root, `--locked --no-dev`), compose `api` service under profile `full`
  - CI workflow, README stub, LICENSE (official AGPL-3.0 text; SHA-256 `0D96A4FF…ABCB0`)
- **Notes:**
  - Ruff 0.17 formats code blocks inside Markdown, so `*.md` is excluded in `pyproject.toml`.
  - The README CI badge assumes the repo name `prior-auth-doc-intelligence`; change it if the repo name differs.
- **M0 done** (commit `f514efe`, pushed). Repo: https://github.com/Vamsi1092/prior-auth-doc-intelligence. CI is green.
- **M1 built, not yet committed:**
  - `domain/{enums,facts,policy,canonical,rules}.py`
  - the demo policy YAML
  - `docs/policy-scope.md`
  - `scripts/rules_demo.py`
  - 119 tests passing
- **M1 design choices to confirm with the user:**
  - Within a leaf, an ambiguous fact (needs_review) outranks a merely unmet fact (insufficient). The plan's rule list had insufficient first.
  - A fact only counts as ambiguous when resolving the ambiguity could make it pass.
  - A month counts as 28 days, and durations are never summed across facts.
  - A note about the opposite side alone already makes NI.5 conflicting.
  - A negated fact is contextual and never contradicts.
- **M2 built, not yet committed:**
  - `src/priorauth/synthetic/{spec,generate}.py`, `scripts/generate_fixtures.py`
  - five packets in `fixtures/cases/case_00{1..5}/` (`spec.yaml`, generated `docs/`, `labels.json`)
  - `docs/annotation-guide.md`
  - 164 tests passing
  - Generation is byte-identical. The rule engine on the labelled facts reproduces every hand-written expected status.
  - mypy treats `pymupdf` as untyped (an override in `pyproject.toml`), because its hints are partial.
- **M1 and M2 committed and pushed** (`86a2156`, `dff78da`). `pyyaml` / `types-pyyaml` are declared and CI uses `setup-uv@v7`.
- **Approved by the user (2026-12-22):** all five M1 design choices listed above, and the policy wording in `docs/policy-scope.md`.

## Progress update (2026-12-22)

- **M3 (persistence and document intake) done and committed.**
  - Tables for policies, cases, documents and `document_segments`; migration `0001` (adds the `langgraph` schema and the immutability triggers by hand).
  - `storage.py`, `documents/{intake,extract}.py`, `services/{cases,documents,policies}.py`, `api/schemas.py`, `api/routes/{cases,documents,policies}.py`.
  - `scripts/seed.py` is idempotent: it loads policy DHP-RAD-014 v1 (confirmed), a proposed v2, and the five sample cases.
  - Verified: 243 tests pass, `alembic check` is clean, ruff and mypy (strict) are clean.
  - Seeded dev database: every case is `supported`, and 3–5 documents / 9–17 segments per case are stored. In SYN-0005, `03_xray_report_scan.pdf` fails with `FILE_IMAGE_ONLY` **by design** (see its `spec.yaml`).
- **Dev notes:**
  - Docker Desktop must be running before integration tests. Without it, about 47 integration tests error out on connection.
  - The database user is `priorauth`, not `postgres`.
- **M4 (vertical slice in demo mode) done.** Built with parallel agents; 403 tests pass, mypy strict clean, `alembic check` clean.
  - Migration `0002`: runs, manifest, facts, findings, evidence, jobs, events, with DB-enforced isolation and immutability triggers.
  - `evidence/validate.py` (citation validator with literal-value guards), `llm/{base,demo}.py`, `services/{runs,jobs}.py`, `graph/{state,builder}.py`, `worker/` (`uv run python -m priorauth.worker [--once]`), `api/routes/runs.py`, `reports/render.py` (JSON).
  - All five demo cases reproduce their labelled findings. Tests also cover a cross-case citation (rejected, then one retry), crash recovery from the checkpoint, and a concurrent job claim.
  - Demo: `uv run python scripts/demo_runs.py` (after `scripts/seed.py`).
- **Checkpointer spike results (LangGraph 1.3.4, checkpoint-postgres 3.3.0):**
  - `search_path=langgraph` works. The tables are `checkpoints`, `checkpoint_blobs`, `checkpoint_writes` and `checkpoint_migrations`.
  - `.setup()` is safe to repeat in sequence; concurrent calls are guarded by an advisory lock.
  - Resuming a finished thread is a silent no-op, and resuming an unknown thread silently starts a new run. So the worker resumes only an `awaiting_review` run whose checkpoint is paused at `await_review`.
  - `invoke(None)` after a crash re-runs only the failed node.
- **Parallel agents:** each agent uses its own test database (`priorauth_test_m5`, `priorauth_test_m6`, set through `TEST_DATABASE_URL`). A shared `priorauth_test` causes cross-truncation failures.
- **M6 (human review and reports) done** (`ac751e9`):
  - Migration `0003`: append-only `review_actions` and immutable `report_snapshots`.
  - Review actions, the resume API, a `finalize_report` node, and JSON and HTML snapshots with content hashes. `PIPELINE_VERSION` is now "2".
  - Open items count leaf requirements only.
  - Scenario: `uv run python scripts/review_scenario.py`.
- **M5 (LLM extraction and baselines) done, apart from the live run:**
  - `llm/{anthropic,cache,factory}.py`, prompt `extract_facts_v1`, and `eval/` (metrics, keyword baseline, CLI; `uv run poe eval`).
  - Provider retries are wired: at most 6 HTTP attempts, then `PROVIDER_UNAVAILABLE`.
  - Dev split: demo has macro F1 1.00. The keyword baseline has accuracy 0.87, macro F1 0.54 and gap recall 0.33.
- **Waiting on the user:**
  - **Approve the paid cassette recording** (about $0.50–0.60): `uv run python -m priorauth.eval.run_eval --split dev --approach llm --cache-mode read_write --cache-dir tests/cassettes/llm --allow-live --confirm-cost`, after `ant auth login` or setting `ANTHROPIC_API_KEY`. Until then, `test_llm_replay` skips.
  - Tests import `httpx2` (the anthropic SDK's transport). It is not declared in the dev group, and adding a dependency needs approval.
  - Replaying a *database* run works only for the same uploaded documents, because segment IDs derive from document IDs. The offline eval replays fine. Derive segment IDs from sha256 plus ordinal only if cross-database replay matters.
- **M7 (Streamlit UI) done** (`011810c`): six pages over HTTP only. *Superseded by ADR 0013: Streamlit has been removed.*
- **Going live is configuration only** (`6aed748`): set `ANTHROPIC_API_KEY` and `EXECUTION_MODE=llm`, run `uv run python -m priorauth.llm.check --ping` (free count_tokens call), then restart the API and worker. LLM mode is proven end to end against a simulated provider. The full Docker stack (`--profile full`) was started from scratch on 2026-12-22; it seeded, ran a case and served the UI.
- **M8 done offline:**
  - `516c0ef`: 30 cases (10 dev, 20 held-out). The held-out lock is committed (combined hash `055916c7…144a`) before any held-out run.
  - `1470632`: batch evaluation with a report and error analysis, plus the single-prompt baseline B1.
  - Dev results: demo 60/60; keyword 50/60 (macro F1 0.52).
- **Docs:** README (problem, user, demo, results, limitations), `docs/architecture.md`, ADRs 0001–0012, `docs/evaluation.md`. 1048 tests pass; CI runs the full suite.
- **Decided with the user (2026-12-22): no live Claude calls until they have a key.** Then:
  1. `llm.check --ping`;
  2. record the dev cassettes (about $2.40 for llm plus single_prompt; commands in `docs/evaluation.md`);
  3. run held-out once (about $4.80);
  4. fill in the LLM rows of the README results table.
- **Still needs a human:** a keyboard-only and real-browser pass through the UI, and the demo video or GIF (one gap, one conflict, one human correction, one additional-document run).
- **2026-12-22: React frontend replaced Streamlit** (ADR 0013). `web/` (React, Vite, TypeScript, Tailwind, shadcn/ui, TanStack Query) covers every screen; the browser walkthrough is done. Streamlit is removed: `ui/`, `tests/ui/`, `.streamlit/`, the `ui` dependency group and the `ui` compose service. Run the UI with `cd web; npm run dev` (http://127.0.0.1:5173) or the `web` service on http://127.0.0.1:3000.
- **Known small items:**
  - `httpx2` is used by tests but not declared.
  - B1 imports private helpers from `llm/anthropic.py`.
  - The Cases page makes two API calls per case.
  - Group findings keep their original status in reviewed reports; only leaves are reviewed.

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
