# Streamlit UI

The browser front end for the PRD workflow. It talks to the API **over HTTP only**
(`ui/client.py`); it never imports `priorauth` and never touches the database.
Synthetic data only: every page shows the synthetic-data banner.

## Run

Three terminals from the project folder (PowerShell):

```powershell
docker compose up -d db
uv run alembic upgrade head
uv run python scripts/seed.py                       # once: fictional policy + sample cases

uv run uvicorn priorauth.api.main:app --host 127.0.0.1 --port 8000   # 1. API
uv run python -m priorauth.worker                                     # 2. worker
uv run streamlit run ui/Home.py --server.address 127.0.0.1             # 3. UI
```

Open http://127.0.0.1:8501. The UI reads `API_BASE_URL` (default `http://127.0.0.1:8000`).

## Pages

| Page | What it does |
|---|---|
| Home (`Home.py`) | API health, the workflow, the sample-case loader command |
| 1 Cases | Search by ref, filter by run/review status, document counts, latest run, open a case |
| 2 New Case | Validated form (`SYN-` refs), then PDF/TXT upload with a per-file outcome |
| 3 Policy | Version history, source, requirement tree, confirmation record; confirm/reject a proposed version |
| 4 Workspace | Context, documents, start analysis, run status and stages (Refresh button, no auto-poll), counts by status, checklist in policy order, highlighted evidence, review actions, finish or cancel |
| 5 Run History | Every run with statuses, timestamps, errors, input set and version metadata |
| 6 Report | Choose a stored snapshot or the latest, view the HTML, download JSON/HTML |

Statuses always show an icon **and** text. Review actions and finalize/cancel send a
client-generated `event_key`/`idempotency_key` that is reused on retry, so a double submit
never duplicates anything. Pages are deep-linkable with `?case_id=...&run_id=...`.

## Tests

```powershell
uv run pytest tests/ui tests/unit/test_ui_client.py -q
```

`tests/ui/conftest.py` serves canned synthetic data through `httpx.MockTransport` and
monkeypatches `client.get_client`, so the AppTest smoke tests need no server or database.
`ui/` is on `pythonpath` (pytest) and `mypy_path` (mypy) in `pyproject.toml`, because
Streamlit runs the pages with `ui/` as the script folder (`import client`, `import components`).
