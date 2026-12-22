"""A duplicate resume never duplicates jobs or reports (FR-24; plan §5.10 step 5)."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from priorauth.config import Settings
from priorauth.db.models import AnalysisRun, ReportSnapshot, WorkflowJob
from priorauth.domain.enums import JobAction
from tests.pipeline import run_worker
from tests.review_helpers import finding_ids, paused_run, resume, review, run_status

pytestmark = pytest.mark.integration


def _jobs(sf: sessionmaker[Session], run_id: str) -> list[WorkflowJob]:
    with sf() as session:
        return list(
            session.scalars(
                select(WorkflowJob).where(
                    WorkflowJob.run_id == uuid.UUID(run_id),
                    WorkflowJob.action == JobAction.RESUME,
                )
            )
        )


def _snapshots(sf: sessionmaker[Session], run_id: str) -> int:
    with sf() as session:
        return int(
            session.scalar(
                select(func.count())
                .select_from(ReportSnapshot)
                .where(ReportSnapshot.run_id == uuid.UUID(run_id))
            )
            or 0
        )


def test_same_key_twice_is_one_job_and_one_report(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    _, run_id = paused_run(client, session_factory, app_settings, test_url, confirmed_policy_id)
    ids = finding_ids(session_factory, run_id)
    action = review(client, ids["NI.3"], "override", new_status="supported", reason="in fax")

    first = resume(client, run_id, key="finish-1")
    second = resume(client, run_id, key="finish-1")

    assert first["created"] is True
    assert second["created"] is False
    assert second["job_id"] == first["job_id"]
    assert first["cutoff_seq"] == action["seq"]
    assert len(_jobs(session_factory, run_id)) == 1
    # A different key while the job is queued is a conflict, not a second job.
    resume(client, run_id, key="finish-2", expected=409)

    assert run_worker(session_factory, app_settings, test_url) == 1
    assert run_worker(session_factory, app_settings, test_url) == 0  # nothing left to do
    assert run_status(session_factory, run_id) == "completed"
    assert _snapshots(session_factory, run_id) == 4  # original + reviewed, json + html

    # After completion: the same key still returns the same job, a new key is a conflict.
    assert resume(client, run_id, key="finish-1")["job_id"] == first["job_id"]
    resume(client, run_id, key="finish-3", expected=409)
    assert len(_jobs(session_factory, run_id)) == 1
    assert _snapshots(session_factory, run_id) == 4
    # Reviews are closed on a completed run.
    review(client, ids["NI.2"], "confirm", expected=409)


def test_resume_payload_carries_intent_and_cutoff(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    _, run_id = paused_run(client, session_factory, app_settings, test_url, confirmed_policy_id)
    resume(client, run_id, key="k1")
    [job] = _jobs(session_factory, run_id)
    assert job.payload == {"intent": "finalize", "cutoff_seq": 0}
    assert job.idempotency_key == "k1"


def test_resume_validation_and_unknown_runs(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    _, run_id = paused_run(client, session_factory, app_settings, test_url, confirmed_policy_id)
    response = client.post(
        f"/runs/{run_id}/resume", json={"intent": "approve", "idempotency_key": "x"}
    )
    assert response.status_code == 422
    assert client.post(f"/runs/{run_id}/resume", json={"intent": "finalize"}).status_code == 422
    resume(client, str(uuid.uuid4()), expected=404)
    # A key that belongs to another run's job is rejected.
    with session_factory() as session:
        start_key = session.scalar(
            select(WorkflowJob.idempotency_key).where(WorkflowJob.run_id == uuid.UUID(run_id))
        )
    assert start_key is not None
    resume(client, run_id, key=start_key, expected=409)


def test_resume_on_a_run_that_is_not_paused_is_a_conflict(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
) -> None:
    from tests.pipeline import seed_case
    from tests.review_helpers import start_run

    seeded = seed_case(session_factory, app_settings, confirmed_policy_id, "case_001")
    run_id = start_run(client, seeded.case_id)  # queued, never processed
    resume(client, run_id, expected=409)


def test_cancel_intent_cancels_without_reports(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    _, run_id = paused_run(client, session_factory, app_settings, test_url, confirmed_policy_id)
    resume(client, run_id, intent="cancel", key="cancel-1")
    assert run_worker(session_factory, app_settings, test_url) == 1
    assert run_status(session_factory, run_id) == "cancelled"
    assert _snapshots(session_factory, run_id) == 0
    with session_factory() as session:
        run = session.get(AnalysisRun, uuid.UUID(run_id))
        assert run is not None
        assert run.error_code is None
    resume(client, run_id, key="cancel-2", expected=409)
