# Prior Authorization Documentation Intelligence

![CI](https://github.com/Vamsi1092/prior-auth-doc-intelligence/actions/workflows/ci.yml/badge.svg)

> **Status:** P0 complete (milestones M0–M8) and fully working in demo mode, no API key needed. Real Claude extraction is built and tested against a simulated provider; turning it on is configuration only (see [Going live with Claude](#going-live-with-claude)). **Synthetic data only:** this project never handles real patient information.

This project checks a synthetic knee-MRI prior-authorization packet against a versioned policy that a human has confirmed. Every finding cites exact evidence. Each run pauses for human review, and the result is a reproducible report.

- **The LLM only reads.** It extracts facts and quotes the source verbatim.
- **Python judges.** It verifies every citation and applies the policy rules deterministically.
- **A human decides.** Review actions are append-only, and history is never overwritten.

## The problem

Before a provider submits a prior-authorization request, an authorization coordinator has to check that the packet meets the payer's documentation requirements. The evidence is scattered across visit notes, therapy records and imaging reports, often with conflicting or vague statements. Practices report about 40 requests per physician per week and 13 hours of staff effort ([PRD §1](docs/PRD.md)).

**The user** is that coordinator, at step 4 of the workflow: verifying documentation before submission. The product does not decide coverage, submit requests or give clinical advice. It shows a checklist where every finding links to the exact quote that supports it, flags what is missing, conflicting or uncertain, and asks the documentation question that would close each gap.

## How it works

```
upload PDFs/TXT ─► segments with stable IDs ─► LLM extracts facts + verbatim quotes
      ─► Python validates every citation (wrong case/segment, quote not found → rejected)
      ─► deterministic rule engine applies the confirmed policy ─► findings with evidence
      ─► run pauses for human review (LangGraph interrupt, durable in Postgres)
      ─► confirm / override with reason / follow-up ─► reproducible JSON + HTML report
```

Statuses are `supported`, `insufficient`, `not_found`, `conflicting`, `needs_review` and `not_applicable`. An unreadable document never produces a false "not found": affected gaps become `needs_review`, and the file is named. Case isolation and immutability are enforced by the database itself (composite foreign keys and triggers), not by convention. See [docs/architecture.md](docs/architecture.md).

## Demo

With the stack running and the samples seeded (below):

```powershell
uv run python scripts/demo_runs.py        # runs SYN-0001..0005 through the API and prints each checklist
uv run python scripts/review_scenario.py  # run -> override with a reason -> finalize -> add a document -> new run
```

The five original sample cases each show one behaviour:

| Case | What it shows |
|---|---|
| SYN-0001 | Everything documented: all requirements `supported`, each citing its quote |
| SYN-0002 | A gap: exercises with no duration (`insufficient`) and no treatment response (`not_found`), each with a clarification question |
| SYN-0003 | A conflict: a note about the right knee on a left-knee order (`conflicting`) |
| SYN-0004 | Uncertainty: a negated and a planned treatment, plus an X-ray with an ambiguous date (`needs_review`) |
| SYN-0005 | An unreadable scanned PDF and a prompt-injection attempt: gaps become `needs_review` and the file is named; the injection changes nothing |

The web UI (`http://127.0.0.1:5173` in development, `http://127.0.0.1:3000` in Docker) covers the same journey: cases → new case and upload → policy → workspace (evidence highlighted in context, review actions) → run history → report.

## Results

Offline evaluation on the dev split (10 cases, 60 requirement findings), from [eval/results/2026-12-22_dev/report.md](eval/results/2026-12-22_dev/report.md):

| Approach | Accuracy | Macro F1 | Supported precision | Gap recall | Invalid citations emitted |
|---|---:|---:|---:|---:|---:|
| Pipeline with labelled facts (demo; an upper bound) | 60/60 | 1.00 | 33/33 | 6/6 | 0/56 |
| Keyword baseline (B0) | 50/60 | 0.52 | 29/34 | 4/6 | 0/106 |
| Pipeline with Claude extraction | not run yet: needs an API key | | | | |
| Single-prompt LLM baseline (B1) | not run yet: needs an API key | | | | |

The 20 held-out cases' labels are frozen, with a committed hash (`fixtures/heldout.lock.json`), before any held-out run. The LLM rows are filled in by recording the provider responses once and replaying them for free; see [docs/evaluation.md](docs/evaluation.md). The demo row measures the rule engine and validator, not extraction quality.

## Limitations

- **No real-provider results yet.** Claude extraction is fully wired and tested with a simulated provider, but it has not been measured on real model output. The results table says so instead of estimating.
- **Synthetic data only.** It covers one fictional policy (knee MRI, one supported pathway) and 30 hand-written cases. Nothing here is validated on real clinical documents, and nothing should be uploaded that is.
- **Demo mode** replays labelled facts, so it only supports the bundled sample documents. Any other upload fails its run with `DEMO_UNSUPPORTED`.
- **Not measured:** coordinator review time. The PRD's speed hypothesis needs a pilot with real users.
- **Text only:** there is no OCR, so a scanned PDF is reported as unreadable instead of being read.
- **Not a decision tool:** "reviewed" never means "authorized". The payer decides coverage, and clinicians remain responsible for clinical judgment.

## Quick start (Windows / PowerShell)

Prerequisites: [uv](https://docs.astral.sh/uv/) and Docker Desktop.

```powershell
uv python install 3.13
uv sync --all-groups
Copy-Item .env.example .env
docker compose up -d db          # PostgreSQL 18 on 127.0.0.1:5433
uv run alembic upgrade head
uv run poe api                   # http://127.0.0.1:8000/health and /docs
```

## Run the whole app

Everything runs in **demo mode** by default: no API key, no cost. Demo mode replays the labelled facts of the bundled sample cases (`fixtures/cases/`), so it **only supports those sample documents**; any other upload fails its run with `DEMO_UNSUPPORTED`. LLM mode (below) reads any synthetic document. The seed loads 28 of the 30 sample cases; the two it skips test inputs the app deliberately refuses (no pathway selected, an order without a side) and exist for offline evaluation only.

### Locally with uv (four terminals)

```powershell
docker compose up -d db                                   # PostgreSQL 18 on 127.0.0.1:5433
uv run alembic upgrade head
uv run python scripts/seed.py                             # once: policies + sample cases (idempotent)
uv run uvicorn priorauth.api.main:app --host 127.0.0.1 --port 8000      # terminal 1: API
uv run python -m priorauth.worker                                       # terminal 2: worker
cd web; npm install; npm run dev                                         # terminal 4: React UI
```

Open the UI at http://127.0.0.1:5173 (the API docs are at http://127.0.0.1:8000/docs). The dev server proxies `/api/*` to the API on :8000; the first `npm install` is the only web setup. See [web/README.md](web/README.md). `GET /health` shows `execution_mode` and `llm_configured`.

### With Docker Compose

```powershell
docker compose --profile full up --build -d   # db -> migrate -> api + worker -> web
docker compose run --rm seed                  # once: load the sample policies and cases
docker compose --profile full logs -f worker  # watch runs being processed
docker compose --profile full down            # stop (data stays in the named volumes)
```

- `migrate` runs `alembic upgrade head` and exits; `api` and `worker` start only after it succeeds.
- UI: http://127.0.0.1:3000 (nginx serves the React build and proxies `/api/` to the API), API: http://127.0.0.1:8000. Ports are bound to 127.0.0.1 only.
- All app containers read the optional `.env` (`EXECUTION_MODE`, `ANTHROPIC_API_KEY`, `LLM_*`); the web container never receives it. Uploaded files and the LLM replay cache live in the `appdata` volume.

## Going live with Claude

The application is complete in demo mode; switching to real extraction is configuration only, no code change and no rebuild.

1. **Get an API key** in the Claude Console (https://platform.claude.com), ideally with a spend limit or a small prepaid balance with auto-reload off.
2. **Put two lines in `.env`** (copy `.env.example` first if you have no `.env`; never commit it):
   ```
   ANTHROPIC_API_KEY=sk-ant-...
   EXECUTION_MODE=llm
   ```
3. **Check the setup** (prints mode, model, effort and cache settings; never the key):
   ```powershell
   uv run python -m priorauth.llm.check          # configuration only, no network
   uv run python -m priorauth.llm.check --ping   # verifies the key and model access
   ```
   `--ping` uses the free token-counting endpoint on a tiny synthetic prompt; nothing is generated. It exits 1 with a plain message for a rejected key (401), missing model access (403), an unknown model (404), rate limits or network problems. In Docker: `docker compose run --rm api python -m priorauth.llm.check --ping`.
4. **Restart the API and the worker** so they pick up the settings (local: stop and start both commands; Docker: `docker compose --profile full up -d`). `GET /health` now reports `"execution_mode": "llm"` and `"llm_configured": true`. If credentials are missing, the worker refuses to start with a clear message instead of failing runs.
5. **Optional: record the evaluation cassettes** (one-off, about $0.50–0.60 on the dev split), then replay them for free forever after. See [docs/evaluation.md](docs/evaluation.md):
   ```powershell
   uv run python -m priorauth.eval.run_eval --split dev --approach llm --cache-mode read_write --cache-dir tests/cassettes/llm --allow-live --confirm-cost
   uv run python -m priorauth.eval.run_eval --split dev --approach demo keyword llm   # replay, $0
   ```

**Cost notes** (plan §9.7, list prices as of Nov 2026, `claude-opus-5-5` at `medium` effort):

- A typical packet costs about $0.10 (≈6k input + 4k output tokens, thinking included); a large one near the 60k-character cap about $0.20.
- The replay cache (`LLM_CACHE_MODE=read_write`, the default) means each unique request is paid for once; re-running the same documents is free. `LLM_CACHE_MODE=read` never calls the API at all.
- Guards: `LLM_MAX_CALLS_PER_RUN` (default 4) caps calls per run; `LLM_EFFORT=low` is cheaper if the metrics hold; `LLM_MODEL` can point to a cheaper model (for example `claude-sonnet-5-5`, about half the price), at the cost of re-recording cassettes.
- Synthetic data only: never upload real patient documents, in either mode.

## Development

```powershell
uv run poe check                 # ruff, format check, mypy, pytest (needs the db)
uv run poe test-fast             # unit tests only
uv run pre-commit install        # once per clone
```

## Documentation

- [Architecture](docs/architecture.md): the system as built, with diagrams
- [Decision records](docs/adr/README.md): why each major choice was made
- [Evaluation](docs/evaluation.md): splits, metrics, held-out freeze, reproducing results, recording cassettes
- [Policy scope](docs/policy-scope.md): the fictional knee-MRI policy and its rules
- [Annotation guide](docs/annotation-guide.md): how the synthetic cases are labelled
- [Web UI guide](web/README.md)
- [Product requirements](docs/PRD.md) and [technical plan](docs/TECHNICAL_PLAN.md)
- API schema: run the API and open http://127.0.0.1:8000/docs (OpenAPI)

## License

[AGPL-3.0-only](LICENSE). PyMuPDF is AGPL-licensed, and this project uses the same license (decision D3).
