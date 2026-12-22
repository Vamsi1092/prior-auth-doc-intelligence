"""Report snapshots (FR-26, FR-27; plan §5.3 finalize_report, §5.10 step 7).

`finalize_run` is the work of the `finalize_report` graph node. In one transaction it
- derives the effective statuses as of the resume job's cutoff,
- renders the `original` report (no reviews, cutoff 0) and the `reviewed` report (cutoff N)
  as JSON and HTML, writes the files under content-hash keys
  (`reports/{run_id}/{sha256}.{format}`) and inserts their snapshots,
- and moves the run to `completed` with `reviewed` or `reviewed_with_open_items`.

Both reports are stored at finalization: the original one documents what the machine said
before any human input, the reviewed one what the reviewer finished with. Re-running is safe:
the reports are deterministic, files are written atomically to the same keys and snapshot rows
use `ON CONFLICT DO NOTHING` on (run, kind, format, cutoff).

The run goes from `awaiting_review` straight to `completed` inside that transaction. It never
commits the intermediate `finalizing` status: the one-active-run-per-case index counts
`finalizing` as active, so committing it would collide with a reanalysis run that was started
while this one was paused (FR-23). The `finalize_report` stage and its run events show the step.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from priorauth.db.models import AnalysisRun, ReportSnapshot
from priorauth.domain.enums import (
    ReportFormat,
    ReportKind,
    RunEventType,
    RunReviewStatus,
    RunStage,
    RunStatus,
)
from priorauth.errors import AppError, ErrorCode
from priorauth.reports import render
from priorauth.services import runs
from priorauth.storage import LocalStorage


@dataclass(frozen=True)
class RenderedReport:
    run_id: uuid.UUID
    kind: ReportKind
    format: ReportFormat
    cutoff_seq: int
    review_status: RunReviewStatus
    data: bytes
    content_hash: str

    @property
    def storage_key(self) -> str:
        return storage_key(self.run_id, self.content_hash, self.format)


def storage_key(run_id: uuid.UUID, content_hash: str, fmt: ReportFormat) -> str:
    return f"reports/{run_id}/{content_hash}.{fmt.value}"


def render_reports(
    session: Session, run_id: uuid.UUID, kind: ReportKind, cutoff_seq: int
) -> list[RenderedReport]:
    """The JSON and HTML bytes of one report, exactly as stored (deterministic)."""
    report = render.build_report(session, run_id, cutoff_seq=cutoff_seq, kind=kind.value)
    return [
        RenderedReport(
            run_id=run_id,
            kind=kind,
            format=fmt,
            cutoff_seq=report["review_cutoff_seq"],
            review_status=RunReviewStatus(report["review_status"]),
            data=data,
            content_hash=render.sha256_hex(data),
        )
        for fmt in (ReportFormat.JSON, ReportFormat.HTML)
        for data in [render.report_bytes(report, fmt.value)]
    ]


def finalize_run(
    sf: sessionmaker[Session], storage: LocalStorage, run_id: uuid.UUID, cutoff_seq: int
) -> RunReviewStatus:
    """Store the original and reviewed reports and complete the run (idempotent)."""
    stage = RunStage.FINALIZE_REPORT
    with sf.begin() as session:
        run = session.get(AnalysisRun, run_id, with_for_update=True)
        if run is None:
            raise AppError(ErrorCode.NOT_FOUND, "Run not found.")
        if run.status is RunStatus.COMPLETED:
            return run.review_status  # a re-run after the commit: nothing left to do
        if run.status is not RunStatus.AWAITING_REVIEW:
            raise AppError(
                ErrorCode.RUN_CONFLICT, f"Run cannot be finalized from {run.status.value}."
            )
        run.stage = stage
        runs.record_event(session, run_id, stage, RunEventType.STAGE_STARTED)

        rendered = [
            *render_reports(session, run_id, ReportKind.ORIGINAL, 0),
            *render_reports(session, run_id, ReportKind.REVIEWED, cutoff_seq),
        ]
        for item in rendered:
            storage.put(item.storage_key, item.data)  # same bytes, same key: safe to repeat
        session.execute(
            insert(ReportSnapshot)
            .values(
                [
                    {
                        "id": uuid.uuid4(),
                        "run_id": run_id,
                        "kind": item.kind,
                        "format": item.format,
                        "review_cutoff_seq": item.cutoff_seq,
                        "content_hash": item.content_hash,
                        "storage_key": item.storage_key,
                        "pipeline_version": run.pipeline_version,
                    }
                    for item in rendered
                ]
            )
            .on_conflict_do_nothing(
                index_elements=["run_id", "kind", "format", "review_cutoff_seq"]
            )
        )
        review_status = rendered[-1].review_status  # the reviewed report's derivation
        run.status = RunStatus.COMPLETED
        run.review_status = review_status
        run.completed_at = run.completed_at or datetime.now(UTC)
        runs.end_stage(
            session,
            run_id,
            stage,
            {
                "cutoff_seq": cutoff_seq,
                "review_status": review_status.value,
                "snapshots": [
                    f"{r.kind.value}:{r.format.value}:{r.content_hash}" for r in rendered
                ],
            },
        )
        return review_status


def list_snapshots(session: Session, run_id: uuid.UUID) -> list[ReportSnapshot]:
    runs.get_run(session, run_id)  # 404 when missing
    stmt = (
        select(ReportSnapshot)
        .where(ReportSnapshot.run_id == run_id)
        .order_by(ReportSnapshot.review_cutoff_seq, ReportSnapshot.kind, ReportSnapshot.format)
    )
    return list(session.scalars(stmt))


def find_snapshot(
    session: Session,
    run_id: uuid.UUID,
    fmt: ReportFormat,
    *,
    kind: ReportKind | None = None,
    cutoff_seq: int | None = None,
) -> ReportSnapshot | None:
    """The stored snapshot that matches, preferring `reviewed` and the latest cutoff."""
    stmt = select(ReportSnapshot).where(
        ReportSnapshot.run_id == run_id, ReportSnapshot.format == fmt
    )
    if kind is not None:
        stmt = stmt.where(ReportSnapshot.kind == kind)
    if cutoff_seq is not None:
        stmt = stmt.where(ReportSnapshot.review_cutoff_seq == cutoff_seq)
    candidates = list(session.scalars(stmt))
    if not candidates:
        return None
    return max(
        candidates,
        key=lambda s: (s.kind is ReportKind.REVIEWED, s.review_cutoff_seq),
    )


def read_snapshot(storage: LocalStorage, snapshot: ReportSnapshot) -> bytes:
    """The stored bytes, verified against the recorded hash."""
    data = storage.get(snapshot.storage_key)
    if render.sha256_hex(data) != snapshot.content_hash:
        raise AppError(ErrorCode.INTERNAL, "A stored report does not match its recorded hash.")
    return data
