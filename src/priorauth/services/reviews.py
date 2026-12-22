"""Human review (FR-21, FR-22, FR-24, FR-25; plan §4.6, §5.10).

Review actions are append-only events: a trigger blocks UPDATE and DELETE, and nothing here
ever changes an original finding. Actions never touch the graph; the graph only learns about
them when a resume job finalizes the run as of a cutoff (`seq`).

Idempotency: a client-generated `event_key` identifies an action. Re-sending the same key
returns the original action and writes nothing; resume uses the job's `idempotency_key`.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from priorauth.db.models import AnalysisRun, FindingRow, ReviewActionRow, WorkflowJob
from priorauth.domain.enums import (
    ACTIVE_JOB_STATUSES,
    JobAction,
    ReviewAction,
    RunReviewStatus,
    RunStatus,
    Status,
)
from priorauth.domain.review import EffectiveFinding, ReviewEvent, effective_findings
from priorauth.errors import AppError, ErrorCode
from priorauth.services import jobs

MAX_REF_CHARS = 100
MAX_REASON_CHARS = 2000


@dataclass(frozen=True)
class NewReviewAction:
    reviewer_ref: str
    action: ReviewAction
    event_key: str
    new_status: Status | None = None
    reason: str | None = None


@dataclass(frozen=True)
class RecordedAction:
    action: ReviewActionRow
    created: bool  # False when the event_key matched an earlier action


def _validate(new: NewReviewAction) -> tuple[str, str | None]:
    reviewer = new.reviewer_ref.strip()
    if not reviewer or len(reviewer) > MAX_REF_CHARS:
        raise AppError(ErrorCode.VALIDATION, "A reviewer reference (1-100 characters) is required.")
    if not new.event_key.strip() or len(new.event_key) > MAX_REF_CHARS:
        raise AppError(ErrorCode.VALIDATION, "An event key (1-100 characters) is required.")
    reason = new.reason.strip() if new.reason else None
    if reason and len(reason) > MAX_REASON_CHARS:
        raise AppError(ErrorCode.VALIDATION, "The reason is limited to 2000 characters.")
    if new.action is ReviewAction.OVERRIDE:
        if new.new_status is None:
            raise AppError(ErrorCode.VALIDATION, "An override needs a new status.")
        if not reason:
            raise AppError(ErrorCode.VALIDATION, "An override needs a reason.")
    elif new.new_status is not None:
        raise AppError(ErrorCode.VALIDATION, "Only an override sets a new status.")
    return reviewer, reason


def _by_event_key(session: Session, event_key: str) -> ReviewActionRow | None:
    return session.scalar(select(ReviewActionRow).where(ReviewActionRow.event_key == event_key))


def _duplicate(existing: ReviewActionRow, finding_id: uuid.UUID) -> RecordedAction:
    if existing.finding_id != finding_id:
        raise AppError(ErrorCode.CONFLICT, "This event key was already used for another finding.")
    return RecordedAction(action=existing, created=False)


def active_job(session: Session, run_id: uuid.UUID) -> WorkflowJob | None:
    return session.scalar(
        select(WorkflowJob).where(
            WorkflowJob.run_id == run_id, WorkflowJob.status.in_(ACTIVE_JOB_STATUSES)
        )
    )


def record_action(session: Session, finding_id: uuid.UUID, new: NewReviewAction) -> RecordedAction:
    """Append one review action (commits). A repeated event key returns the original action."""
    reviewer, reason = _validate(new)
    existing = _by_event_key(session, new.event_key)
    if existing is not None:
        return _duplicate(existing, finding_id)

    finding = session.get(FindingRow, finding_id)
    if finding is None:
        raise AppError(ErrorCode.NOT_FOUND, "Finding not found.")
    # The row lock serializes actions with resume requests for the same run.
    run = session.get(AnalysisRun, finding.run_id, with_for_update=True)
    if run is None:  # pragma: no cover - the FK guarantees it
        raise AppError(ErrorCode.NOT_FOUND, "Run not found.")
    if run.status is not RunStatus.AWAITING_REVIEW:
        raise AppError(
            ErrorCode.RUN_CONFLICT,
            f"Review actions are accepted only while the run awaits review (it is "
            f"{run.status.value}).",
        )
    if active_job(session, run.id) is not None:
        raise AppError(
            ErrorCode.RUN_CONFLICT, "Finalization was already requested; the review is closed."
        )

    action_id = uuid.uuid4()
    inserted = session.scalar(
        insert(ReviewActionRow)
        .values(
            id=action_id,
            run_id=run.id,
            finding_id=finding.id,
            reviewer_ref=reviewer,
            action=new.action,
            new_status=new.new_status,
            reason=reason,
            event_key=new.event_key,
        )
        .on_conflict_do_nothing(index_elements=["event_key"])
        .returning(ReviewActionRow.id)
    )
    if inserted is None:  # a concurrent request with the same key won the race
        session.rollback()
        existing = _by_event_key(session, new.event_key)
        if existing is None:  # pragma: no cover - the conflict proves it exists
            raise AppError(ErrorCode.CONFLICT, "The review action could not be stored.")
        return _duplicate(existing, finding_id)
    if run.review_status is RunReviewStatus.UNREVIEWED:
        run.review_status = RunReviewStatus.IN_PROGRESS
    session.commit()
    row = session.get(ReviewActionRow, action_id)
    assert row is not None  # noqa: S101 - just inserted
    return RecordedAction(action=row, created=True)


def list_actions(
    session: Session, run_id: uuid.UUID, *, cutoff_seq: int | None = None
) -> list[ReviewActionRow]:
    stmt = select(ReviewActionRow).where(ReviewActionRow.run_id == run_id)
    if cutoff_seq is not None:
        stmt = stmt.where(ReviewActionRow.seq <= cutoff_seq)
    return list(session.scalars(stmt.order_by(ReviewActionRow.seq)))


def current_cutoff(session: Session, run_id: uuid.UUID) -> int:
    """The highest `seq` recorded for the run, or 0 when nobody has acted yet."""
    value = session.scalar(
        select(func.max(ReviewActionRow.seq)).where(ReviewActionRow.run_id == run_id)
    )
    return int(value or 0)


def to_events(rows: Sequence[ReviewActionRow]) -> list[ReviewEvent[uuid.UUID]]:
    return [
        ReviewEvent(seq=r.seq, finding_id=r.finding_id, action=r.action, new_status=r.new_status)
        for r in rows
    ]


def effective(
    session: Session, run_id: uuid.UUID, cutoff_seq: int
) -> dict[uuid.UUID, EffectiveFinding[uuid.UUID]]:
    """Every finding of the run, as reviewed up to and including `cutoff_seq`."""
    findings = session.scalars(select(FindingRow).where(FindingRow.run_id == run_id))
    originals = {f.id: f.status for f in findings}
    actions = to_events(list_actions(session, run_id, cutoff_seq=cutoff_seq))
    return effective_findings(originals, actions, cutoff_seq)


def action_dict(row: ReviewActionRow) -> dict[str, Any]:
    """A JSON-ready action, as it appears in reports (immutable fields only)."""
    return {
        "seq": row.seq,
        "finding_id": str(row.finding_id),
        "reviewer_ref": row.reviewer_ref,
        "action": row.action.value,
        "new_status": row.new_status.value if row.new_status else None,
        "reason": row.reason,
        "created_at": row.created_at.isoformat(),
    }


# ------------------------------------------------------------------ resume (plan §5.10)


@dataclass(frozen=True)
class ResumeRequest:
    intent: str  # finalize | cancel
    idempotency_key: str
    requested_by: str | None = None


@dataclass(frozen=True)
class ResumeQueued:
    job: WorkflowJob
    created: bool


def request_resume(session: Session, run_id: uuid.UUID, request: ResumeRequest) -> ResumeQueued:
    """Enqueue the job that resumes a paused run (commits).

    The same idempotency key returns the same job. A run that is not awaiting review, or that
    already has an active job, gets a conflict. The cutoff is fixed here: the highest `seq`.
    """
    if request.intent not in ("finalize", "cancel"):
        raise AppError(ErrorCode.VALIDATION, "intent must be finalize or cancel.")
    # Lock first: concurrent requests for the run (same key or not) are serialized here.
    run = session.get(AnalysisRun, run_id, with_for_update=True)
    if run is None:
        raise AppError(ErrorCode.NOT_FOUND, "Run not found.")
    existing = session.scalar(
        select(WorkflowJob).where(WorkflowJob.idempotency_key == request.idempotency_key)
    )
    if existing is not None:
        session.rollback()  # release the lock
        if existing.run_id != run_id or existing.action is not JobAction.RESUME:
            raise AppError(ErrorCode.CONFLICT, "This idempotency key was used for another job.")
        return ResumeQueued(job=existing, created=False)
    if run.status is not RunStatus.AWAITING_REVIEW:
        raise AppError(
            ErrorCode.RUN_CONFLICT,
            f"Only a run awaiting review can be resumed (it is {run.status.value}).",
        )
    if active_job(session, run_id) is not None:
        raise AppError(ErrorCode.RUN_CONFLICT, "A job for this run is already queued or running.")
    payload: dict[str, Any] = {
        "intent": request.intent,
        "cutoff_seq": current_cutoff(session, run_id),
    }
    if request.requested_by:
        payload["requested_by"] = request.requested_by
    job = jobs.enqueue_job(
        session,
        run_id,
        JobAction.RESUME,
        idempotency_key=request.idempotency_key,
        payload=payload,
    )
    session.commit()
    return ResumeQueued(job=job, created=True)
