"""Run all five sample cases through the API and print each checklist (M4 demo, demo mode).

    docker compose up -d db
    uv run alembic upgrade head
    uv run python scripts/seed.py
    uv run python scripts/demo_runs.py

Everything runs in this process: the FastAPI app (through its HTTP interface, via TestClient)
and one worker with the real LangGraph graph and Postgres checkpointer. Each invocation starts
a new run per case; earlier runs and their findings are never changed (FR-23).
"""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from priorauth.api.main import create_app
from priorauth.config import get_settings
from priorauth.db.models import Case
from priorauth.db.session import get_engine, get_sessionmaker
from priorauth.worker.main import Worker, checkpointer, make_extractor

# The five original sample cases, one behaviour each (see README "Demo").
SAMPLE_REFS = [f"SYN-000{i}" for i in range(1, 6)]

ICON = {
    "supported": "[ OK ]",
    "insufficient": "[INSF]",
    "not_found": "[MISS]",
    "conflicting": "[CONF]",
    "needs_review": "[ ?? ]",
    "not_applicable": "[ -- ]",
}


def main() -> None:
    settings = get_settings()
    client = TestClient(create_app(settings))
    with Session(get_engine()) as session:
        sample = list(
            session.scalars(
                select(Case)
                .where(Case.synthetic_patient_ref.in_(SAMPLE_REFS))
                .order_by(Case.synthetic_patient_ref)
            )
        )
    if not sample:
        raise SystemExit("No sample cases found: run `uv run python scripts/seed.py` first.")

    started: list[tuple[str, str]] = []
    for case in sample:
        response = client.post(f"/cases/{case.id}/runs", json={})
        if response.status_code != 202:
            print(f"{case.synthetic_patient_ref}: could not start ({response.json()})")
            continue
        started.append((case.synthetic_patient_ref, response.json()["run_id"]))

    with checkpointer(settings.checkpoint_db_url.get_secret_value()) as saver:
        Worker(get_sessionmaker(), settings, saver, make_extractor(settings)).run_until_idle()

    for ref, run_id in started:
        run = client.get(f"/runs/{run_id}").json()
        print(f"\n{ref}  run {run_id}  status={run['status']}")
        if run.get("error_code"):
            print(f"  failed: {run['error_code']}: {run.get('error_detail')}")
            continue
        unreadable = run["completeness"].get("unreadable_documents", [])
        if unreadable:
            names = ", ".join(u["filename"] for u in unreadable)
            print(f"  unreadable documents (gaps become needs_review): {names}")
        for finding in run["findings"]:
            key = finding["requirement_key"]
            if "." not in key:
                continue  # groups and gates: the leaves tell the story
            print(f"  {ICON[finding['status']]} {key:<5} {finding['explanation']}")
            if finding.get("clarification_question"):
                print(f"         question: {finding['clarification_question']}")


if __name__ == "__main__":
    main()
