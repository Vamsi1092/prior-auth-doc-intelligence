"""Durability of the review pause (FR-24; plan §5.9, §5.10): restarts, crashes, the guard."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from priorauth.config import Settings
from priorauth.db.models import AnalysisRun, ReportSnapshot, RunEvent, WorkflowJob
from priorauth.domain.enums import JobAction, JobStatus, RunErrorCode, RunStatus
from priorauth.llm.demo import DemoExtractor
from priorauth.services import reports, runs
from priorauth.worker.main import Worker, checkpointer
from tests.pipeline import checkpoint_url, run_worker
from tests.review_helpers import finding_ids, paused_run, resume, review, run_status

pytestmark = pytest.mark.integration


def _worker(sf: sessionmaker[Session], settings: Settings, saver: Any, owner: str) -> Worker:
    return Worker(sf, settings, saver, DemoExtractor(settings.fixtures_dir), owner=owner)


def test_worker_restart_while_paused_keeps_the_pause_and_resume_works_after(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    # Worker 1 runs the analysis to the pause, then its process (and connection) goes away.
    _, run_id = paused_run(client, session_factory, app_settings, test_url, confirmed_policy_id)
    ids = finding_ids(session_factory, run_id)
    review(client, ids["NI.3"], "override", new_status="supported", reason="found in referral")

    # A brand-new worker with a brand-new checkpointer connection.
    with checkpointer(checkpoint_url(test_url)) as saver:
        worker = _worker(session_factory, app_settings, saver, "w-restarted")
        config: Any = {"configurable": {"thread_id": run_id}}
        snapshot = worker.graph.get_state(config)
        assert snapshot.next == ("await_review",)  # the pause lives in Postgres
        assert worker.run_until_idle() == 0  # nothing to do: no job, nothing runs on its own
        assert run_status(session_factory, run_id) == "awaiting_review"

        resume(client, run_id)
        assert worker.run_until_idle() == 1
        assert worker.graph.get_state(config).next == ()

    with session_factory() as session:
        run = session.get(AnalysisRun, uuid.UUID(run_id))
        assert run is not None
        assert run.status is RunStatus.COMPLETED
        assert run.review_status.value == "reviewed_with_open_items"  # NI.2 is insufficient
        assert run.completed_at is not None
        stages = [
            e.stage
            for e in session.scalars(
                select(RunEvent)
                .where(RunEvent.run_id == run.id, RunEvent.event_type == "stage_started")
                .order_by(RunEvent.id)
            )
        ]
    # The analysis stages ran once; resuming only ran finalize_report.
    assert stages.count("extract_facts") == 1
    assert stages.count("finalize_report") == 1


def test_crash_during_finalize_is_recovered_by_the_next_worker(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, run_id = paused_run(client, session_factory, app_settings, test_url, confirmed_policy_id)
    resume(client, run_id, key="finish")

    real = reports.finalize_run
    calls: list[int] = []

    def crashing(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        if len(calls) == 1:
            raise KeyboardInterrupt  # the process dies mid-node (not an ordinary error)
        return real(*args, **kwargs)

    monkeypatch.setattr(reports, "finalize_run", crashing)
    with checkpointer(checkpoint_url(test_url)) as saver:
        with pytest.raises(KeyboardInterrupt):
            _worker(session_factory, app_settings, saver, "w1").run_once()
        # The resume was consumed by the checkpoint; the run is still awaiting review.
        assert run_status(session_factory, run_id) == "awaiting_review"
        with session_factory.begin() as session:
            session.execute(
                update(WorkflowJob)
                .where(WorkflowJob.run_id == uuid.UUID(run_id))
                .values(lease_expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )
    # A different worker process (new checkpointer) re-claims the lease and finishes.
    with checkpointer(checkpoint_url(test_url)) as saver:
        assert _worker(session_factory, app_settings, saver, "w2").run_until_idle() == 1

    assert len(calls) == 2
    assert run_status(session_factory, run_id) == "completed"
    with session_factory() as session:
        job = session.scalar(
            select(WorkflowJob).where(
                WorkflowJob.run_id == uuid.UUID(run_id), WorkflowJob.action == JobAction.RESUME
            )
        )
        assert job is not None
        assert job.status is JobStatus.SUCCEEDED
        assert job.attempts == 2
        snapshots = session.scalars(
            select(ReportSnapshot).where(ReportSnapshot.run_id == uuid.UUID(run_id))
        ).all()
        assert len(snapshots) == 4


def test_finalize_report_is_idempotent_when_run_twice(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    from priorauth.storage import LocalStorage

    _, run_id = paused_run(client, session_factory, app_settings, test_url, confirmed_policy_id)
    storage = LocalStorage(app_settings.storage_dir)
    first = reports.finalize_run(session_factory, storage, uuid.UUID(run_id), 0)
    second = reports.finalize_run(session_factory, storage, uuid.UUID(run_id), 0)
    assert first == second
    with session_factory() as session:
        count = len(
            session.scalars(
                select(ReportSnapshot).where(ReportSnapshot.run_id == uuid.UUID(run_id))
            ).all()
        )
    assert count == 4


@pytest.mark.parametrize("tamper", ["pipeline_version", "policy_config_hash"])
def test_incompatible_checkpoint_fails_the_run_instead_of_resuming(
    tamper: str,
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, run_id = paused_run(client, session_factory, app_settings, test_url, confirmed_policy_id)
    resume(client, run_id)
    if tamper == "pipeline_version":
        # A deploy with a new graph topology meets a checkpoint written by the old one.
        monkeypatch.setattr(runs, "PIPELINE_VERSION", "999")
    else:
        # The checkpoint claims another policy configuration.
        with checkpointer(checkpoint_url(test_url)) as saver:
            worker = _worker(session_factory, app_settings, saver, "tamper")
            config: Any = {"configurable": {"thread_id": run_id}}
            values = worker.graph.get_state(config).values
            assert values["policy_config_hash"]
            worker.graph.update_state(
                config, {"policy_config_hash": "0" * 64}, as_node="persist_findings"
            )
            assert worker.graph.get_state(config).next == ("await_review",)

    assert run_worker(session_factory, app_settings, test_url) == 1

    with session_factory() as session:
        run = session.get(AnalysisRun, uuid.UUID(run_id))
        assert run is not None
        assert run.status is RunStatus.FAILED
        assert run.error_code is RunErrorCode.CHECKPOINT_INCOMPATIBLE
        assert not session.scalars(
            select(ReportSnapshot).where(ReportSnapshot.run_id == run.id)
        ).all()
        job = session.scalar(
            select(WorkflowJob).where(
                WorkflowJob.run_id == run.id, WorkflowJob.action == JobAction.RESUME
            )
        )
        assert job is not None
        assert job.status is JobStatus.FAILED
