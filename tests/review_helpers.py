"""Test helpers for M6: drive a run to the review pause, act on findings, resume."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from priorauth.config import Settings
from priorauth.db.models import AnalysisRun, FindingRow
from tests.pipeline import run_worker, seed_case


def start_run(client: TestClient, case_id: str) -> str:
    response = client.post(f"/cases/{case_id}/runs", json={})
    assert response.status_code == 202, response.text
    run_id: str = response.json()["run_id"]
    return run_id


def paused_run(
    client: TestClient,
    sf: sessionmaker[Session],
    settings: Settings,
    test_url: str,
    policy_id: str,
    case_key: str = "case_002",
) -> tuple[str, str]:
    """(case_id, run_id) of a demo run that is paused at the review interrupt."""
    seeded = seed_case(sf, settings, policy_id, case_key)
    run_id = start_run(client, seeded.case_id)
    assert run_worker(sf, settings, test_url) == 1
    assert run_status(sf, run_id) == "awaiting_review"
    return seeded.case_id, run_id


def run_status(sf: sessionmaker[Session], run_id: str) -> str:
    with sf() as session:
        run = session.get(AnalysisRun, uuid.UUID(run_id))
        assert run is not None
        return run.status.value


def finding_ids(sf: sessionmaker[Session], run_id: str) -> dict[str, str]:
    """requirement key -> finding id."""
    with sf() as session:
        rows = session.scalars(select(FindingRow).where(FindingRow.run_id == uuid.UUID(run_id)))
        return {r.requirement_key: str(r.id) for r in rows}


def review(
    client: TestClient,
    finding_id: str,
    action: str,
    *,
    event_key: str | None = None,
    reviewer_ref: str = "reviewer:test",
    new_status: str | None = None,
    reason: str | None = None,
    expected: int = 201,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "reviewer_ref": reviewer_ref,
        "action": action,
        "event_key": event_key or f"ev-{uuid.uuid4()}",
    }
    if new_status is not None:
        body["new_status"] = new_status
    if reason is not None:
        body["reason"] = reason
    response = client.post(f"/findings/{finding_id}/reviews", json=body)
    assert response.status_code == expected, response.text
    data: dict[str, Any] = response.json()
    return data


def resume(
    client: TestClient,
    run_id: str,
    *,
    intent: str = "finalize",
    key: str | None = None,
    expected: int = 202,
) -> dict[str, Any]:
    response = client.post(
        f"/runs/{run_id}/resume",
        json={"intent": intent, "idempotency_key": key or f"resume-{uuid.uuid4()}"},
    )
    assert response.status_code == expected, response.text
    data: dict[str, Any] = response.json()
    return data
