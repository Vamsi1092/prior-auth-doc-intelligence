# Prior Authorization Documentation Intelligence

![CI](https://github.com/Vamsi1092/prior-auth-doc-intelligence/actions/workflows/ci.yml/badge.svg)

> **Status:** early development (milestone M0, Foundation). **Synthetic data only:** this project never handles real patient information.

This project checks a synthetic knee-MRI prior-authorization packet against a versioned policy that a human has confirmed. Every finding cites exact evidence. Each run pauses for human review, and the result is a reproducible report.

- **The LLM only reads.** It extracts facts and quotes the source verbatim.
- **Python judges.** It verifies every citation and applies the policy rules deterministically.
- **A human decides.** Review actions are append-only, and history is never overwritten.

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

Everything runs in **demo mode** by default: no API key, no cost. Demo mode replays the labelled facts of the five bundled sample cases (`fixtures/cases/`), so it **only supports those sample documents**; any other upload fails its run with `DEMO_UNSUPPORTED`. LLM mode (below) reads any synthetic document.

### Locally with uv (three terminals)

```powershell
docker compose up -d db                                   # PostgreSQL 18 on 127.0.0.1:5433
uv run alembic upgrade head
uv run python scripts/seed.py                             # once: policies + cases SYN-0001..SYN-0005
uv run uvicorn priorauth.api.main:app --host 127.0.0.1 --port 8000      # terminal 1: API
uv run python -m priorauth.worker                                       # terminal 2: worker
uv run streamlit run ui/app.py --server.address 127.0.0.1               # terminal 3: UI
```

Open the UI at http://127.0.0.1:8501 (the API docs are at http://127.0.0.1:8000/docs). `GET /health` shows `execution_mode` and `llm_configured`.

### With Docker Compose

```powershell
docker compose --profile full up --build -d   # db -> migrate -> api + worker -> ui
docker compose run --rm seed                  # once: load the sample policies and cases
docker compose --profile full logs -f worker  # watch runs being processed
docker compose --profile full down            # stop (data stays in the named volumes)
```

- `migrate` runs `alembic upgrade head` and exits; `api` and `worker` start only after it succeeds.
- UI: http://127.0.0.1:8501, API: http://127.0.0.1:8000. Ports are bound to 127.0.0.1 only.
- All app containers read the optional `.env` (`EXECUTION_MODE`, `ANTHROPIC_API_KEY`, `LLM_*`); the UI container never receives it. Uploaded files and the LLM replay cache live in the `appdata` volume.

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

- [Product requirements](docs/PRD.md)
- [Technical plan](docs/TECHNICAL_PLAN.md)

## License

[AGPL-3.0-only](LICENSE). PyMuPDF is AGPL-licensed, and this project uses the same license (decision D3).
