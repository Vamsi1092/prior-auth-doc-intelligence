"""A small durable job queue on Postgres (plan §3.3, §5.8).

A worker claims one job at a time with `FOR UPDATE SKIP LOCKED`, so concurrent workers never
receive the same job. A claim is a lease: if the worker dies, the lease expires and another
worker re-claims the job (with `attempts` incremented). Completing, failing or extending a job
only works for the current lease owner while the job is still running, so a worker whose lease
was taken over cannot overwrite the new owner's outcome.

`enqueue_job` joins the caller's transaction (the run row and its job commit together); the
claim/complete/fail/extend functions each run in their own short transaction.
"""

import re
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from priorauth.db.models import WorkflowJob
from priorauth.domain.enums import JobAction, JobStatus

MAX_ERROR_CHARS = 500
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


@dataclass(frozen=True)
class ClaimedJob:
    id: uuid.UUID
    run_id: uuid.UUID
    action: JobAction
    payload: dict[str, Any]
    attempts: int
    max_attempts: int
    lease_owner: str


def enqueue_job(
    session: Session,
    run_id: uuid.UUID,
    action: JobAction,
    *,
    idempotency_key: str,
    payload: dict[str, Any] | None = None,
) -> WorkflowJob:
    """Add a queued job to the session. Does not commit: the caller owns the transaction.

    The database rejects a second queued/running job for the same run
    (`uq_workflow_jobs_one_active_per_run`) and a reused idempotency key.
    """
    job = WorkflowJob(
        id=uuid.uuid4(),
        run_id=run_id,
        action=action,
        status=JobStatus.QUEUED,
        payload=dict(payload or {}),
        attempts=0,
        idempotency_key=idempotency_key,
    )
    session.add(job)
    session.flush()
    return job


_CLAIM_SQL = text(
    """
    UPDATE workflow_jobs
    SET status = 'running',
        attempts = attempts + 1,
        lease_owner = :owner,
        lease_expires_at = now() + make_interval(secs => :lease_seconds),
        updated_at = now()
    WHERE id = (
        SELECT id FROM workflow_jobs
        WHERE (status = 'queued' AND available_at <= now())
           OR (status = 'running' AND lease_expires_at < now())
        ORDER BY available_at, created_at
        FOR UPDATE SKIP LOCKED
        LIMIT 1
    )
    RETURNING id, run_id, action, payload, attempts, max_attempts, lease_owner
    """
)


def claim_next_job(
    session_factory: sessionmaker[Session], owner: str, *, lease_seconds: int = 600
) -> ClaimedJob | None:
    """Claim the oldest available job (or one whose lease expired), or return None."""
    with session_factory() as session, session.begin():
        row = (
            session.execute(_CLAIM_SQL, {"owner": owner, "lease_seconds": lease_seconds})
            .mappings()
            .one_or_none()
        )
    if row is None:
        return None
    return ClaimedJob(
        id=row["id"],
        run_id=row["run_id"],
        action=JobAction(row["action"]),
        payload=dict(row["payload"] or {}),
        attempts=row["attempts"],
        max_attempts=row["max_attempts"],
        lease_owner=row["lease_owner"],
    )


def _update_owned(
    session_factory: sessionmaker[Session], job: ClaimedJob, set_clause: str, **params: Any
) -> bool:
    statement = text(
        f"UPDATE workflow_jobs SET {set_clause}, updated_at = now() "  # noqa: S608 - fixed clauses
        "WHERE id = :id AND lease_owner = :owner AND status = 'running'"
    )
    with session_factory() as session, session.begin():
        result = session.execute(statement, {"id": job.id, "owner": job.lease_owner, **params})
        return bool(getattr(result, "rowcount", 0) == 1)


def complete_job(session_factory: sessionmaker[Session], job: ClaimedJob) -> bool:
    """Mark the job succeeded. False if this worker no longer owns a running lease."""
    return _update_owned(session_factory, job, "status = 'succeeded', lease_expires_at = NULL")


def sanitize_error(error: str) -> str:
    """One short line without control characters (no provider bodies, no document text)."""
    cleaned = _CONTROL_CHARS.sub(" ", error).replace("\n", " ").strip()
    return cleaned[:MAX_ERROR_CHARS]


def fail_job(session_factory: sessionmaker[Session], job: ClaimedJob, error: str) -> bool:
    """Mark the job failed with a sanitized, truncated error. False if the lease was lost."""
    return _update_owned(
        session_factory,
        job,
        "status = 'failed', lease_expires_at = NULL, last_error = :error",
        error=sanitize_error(error),
    )


def extend_lease(
    session_factory: sessionmaker[Session], job: ClaimedJob, *, lease_seconds: int = 600
) -> bool:
    """Push the lease deadline forward (a heartbeat). False if the lease was lost."""
    return _update_owned(
        session_factory,
        job,
        "lease_expires_at = now() + make_interval(secs => :lease_seconds)",
        lease_seconds=lease_seconds,
    )


__all__ = [
    "ClaimedJob",
    "claim_next_job",
    "complete_job",
    "enqueue_job",
    "extend_lease",
    "fail_job",
    "sanitize_error",
]
