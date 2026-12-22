"""The Postgres job queue (plan §3.3, §5.8): concurrent claims, leases and ownership."""

import threading
import uuid
from collections import Counter
from datetime import date

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from priorauth.db.models import AnalysisRun, WorkflowJob
from priorauth.domain.enums import (
    CaseLaterality,
    ExecutionMode,
    JobAction,
    JobStatus,
    Pathway,
    Procedure,
    RunReviewStatus,
    RunStatus,
)
from priorauth.services.cases import NewCase, create_case
from priorauth.services.jobs import (
    ClaimedJob,
    claim_next_job,
    complete_job,
    enqueue_job,
    extend_lease,
    fail_job,
)

pytestmark = pytest.mark.integration


def _runs_with_jobs(
    session_factory: sessionmaker[Session], policy_id: str, count: int
) -> list[uuid.UUID]:
    """One case, one queued run and one queued start job per item; returns the job IDs."""
    job_ids = []
    with session_factory() as session:
        for i in range(count):
            case = create_case(
                session,
                NewCase(
                    synthetic_patient_ref=f"SYN-JOB-{i:03d}",
                    procedure=Procedure.KNEE_MRI,
                    laterality=CaseLaterality.LEFT,
                    request_date=date(2026, 11, 3),
                    selected_pathway=Pathway.NON_INJURY_PERSISTENT_PAIN,
                    policy_version_id=uuid.UUID(policy_id),
                ),
            )
            with session.begin():
                run = AnalysisRun(
                    id=uuid.uuid4(),
                    case_id=case.id,
                    policy_version_id=uuid.UUID(policy_id),
                    selected_pathway=Pathway.NON_INJURY_PERSISTENT_PAIN,
                    case_snapshot={},
                    thread_id=uuid.uuid4().hex,
                    status=RunStatus.QUEUED,
                    review_status=RunReviewStatus.UNREVIEWED,
                    execution_mode=ExecutionMode.DEMO,
                    pipeline_version="test-1",
                    config_hash="0" * 64,
                )
                session.add(run)
                session.flush()
                job = enqueue_job(
                    session,
                    run.id,
                    JobAction.START,
                    idempotency_key=f"start:{run.id}",
                    payload={"n": i},
                )
                job_ids.append(job.id)
    return job_ids


def test_concurrent_workers_claim_each_job_exactly_once(
    session_factory: sessionmaker[Session], confirmed_policy_id: str
) -> None:
    job_ids = _runs_with_jobs(session_factory, confirmed_policy_id, 20)
    workers = 4
    barrier = threading.Barrier(workers)
    claimed: list[ClaimedJob] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    def work(owner: str) -> None:
        try:
            barrier.wait()
            while (job := claim_next_job(session_factory, owner)) is not None:
                with lock:
                    claimed.append(job)
        except BaseException as exc:  # surfaced in the main thread
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(f"worker-{n}",)) for n in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    assert errors == []
    counts = Counter(job.id for job in claimed)
    assert set(counts) == set(job_ids)
    assert all(n == 1 for n in counts.values())
    assert all(job.attempts == 1 and job.action is JobAction.START for job in claimed)


def test_expired_lease_is_reclaimed_and_old_owner_loses_it(
    engine: Engine, session_factory: sessionmaker[Session], confirmed_policy_id: str
) -> None:
    (job_id,) = _runs_with_jobs(session_factory, confirmed_policy_id, 1)
    first = claim_next_job(session_factory, "worker-a")
    assert first is not None
    assert first.id == job_id
    assert first.payload == {"n": 0}
    assert claim_next_job(session_factory, "worker-b") is None  # lease still valid

    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE workflow_jobs SET lease_expires_at = now() - interval '1 second' "
                "WHERE id = :id"
            ),
            {"id": job_id},
        )
    second = claim_next_job(session_factory, "worker-b")

    assert second is not None
    assert second.id == job_id
    assert second.attempts == 2
    assert second.lease_owner == "worker-b"
    assert complete_job(session_factory, first) is False
    assert extend_lease(session_factory, first) is False
    assert fail_job(session_factory, first, "late") is False
    assert extend_lease(session_factory, second) is True
    assert complete_job(session_factory, second) is True
    assert complete_job(session_factory, second) is False  # no longer running

    with session_factory() as session:
        job = session.get(WorkflowJob, job_id)
        assert job is not None
        assert job.status is JobStatus.SUCCEEDED


def test_fail_job_records_a_sanitized_short_error(
    session_factory: sessionmaker[Session], confirmed_policy_id: str
) -> None:
    (job_id,) = _runs_with_jobs(session_factory, confirmed_policy_id, 1)
    job = claim_next_job(session_factory, "worker-a")
    assert job is not None

    assert fail_job(session_factory, job, "boom\nline two\x00" + "x" * 2000) is True

    with session_factory() as session:
        row = session.get(WorkflowJob, job_id)
        assert row is not None
        assert row.status is JobStatus.FAILED
        assert row.last_error is not None
        assert row.last_error.startswith("boom line two")
        assert len(row.last_error) <= 500
        assert "\n" not in row.last_error


def test_job_available_in_the_future_is_not_claimed(
    engine: Engine, session_factory: sessionmaker[Session], confirmed_policy_id: str
) -> None:
    (job_id,) = _runs_with_jobs(session_factory, confirmed_policy_id, 1)
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE workflow_jobs SET available_at = now() + interval '1 hour' WHERE id = :id"
            ),
            {"id": job_id},
        )

    assert claim_next_job(session_factory, "worker-a") is None


def test_idempotency_key_is_unique(
    session_factory: sessionmaker[Session], confirmed_policy_id: str
) -> None:
    _runs_with_jobs(session_factory, confirmed_policy_id, 1)
    with session_factory() as session:
        run_id = session.scalars(text("SELECT run_id FROM workflow_jobs")).one()
    with session_factory() as session, session.begin():
        session.execute(text("UPDATE workflow_jobs SET status = 'succeeded'"))
    with pytest.raises(IntegrityError), session_factory() as session, session.begin():
        enqueue_job(session, run_id, JobAction.RESUME, idempotency_key=f"start:{run_id}")
