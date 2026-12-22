"""Analysis runs (FR-12, FR-13, FR-16-FR-19, FR-23, FR-28; plan §3.2, §5.3).

`create_run` is the API side: a run, its immutable input manifest and a start job, in one
transaction. The other public functions are the work of the graph nodes; each one owns its
transaction and is safe to run twice (LangGraph runs a node at least once).
"""

import hashlib
import json
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from priorauth.config import Settings
from priorauth.db.models import (
    AnalysisRun,
    Case,
    Document,
    DocumentSegment,
    ExtractedFact,
    FindingEvidence,
    FindingRow,
    PolicyRequirement,
    PolicyVersion,
    RunDocument,
    RunEvent,
    WorkflowJob,
)
from priorauth.domain.enums import (
    EvidenceRelationship,
    ExecutionMode,
    JobAction,
    Laterality,
    Pathway,
    PolicyReviewStatus,
    ProcessingStatus,
    RunErrorCode,
    RunEventType,
    RunReviewStatus,
    RunStage,
    RunStatus,
    ScopeStatus,
    Status,
    ValidationStatus,
)
from priorauth.domain.facts import Fact, FactLLM
from priorauth.domain.policy import Policy
from priorauth.domain.rules import CaseContext, Coverage
from priorauth.errors import AppError, ErrorCode
from priorauth.evidence.validate import SegmentText, ValidationResult, summarize, validate_fact
from priorauth.graph.state import ComputedFinding, StageError
from priorauth.llm.base import (
    DocumentInput,
    ExtractionError,
    ExtractionRequest,
    FactExtractor,
    FeedbackItem,
    SegmentInput,
    segment_marker,
)
from priorauth.llm.demo import DEMO_MODEL_ID
from priorauth.services import jobs, policies

PIPELINE_VERSION = "2"  # bump when graph topology or node semantics change (checkpoint guard)
# "2" (M6): finalize_report node after await_review.
_FINDING_NAMESPACE = uuid.UUID("0c6a3f0e-2b7d-4f3e-9a51-7d2f6b1c8e42")

SessionFactory = sessionmaker[Session]


def _now() -> datetime:
    return datetime.now(UTC)


def _sha256_json(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def finding_id(run_id: uuid.UUID, requirement_key: str) -> uuid.UUID:
    """Deterministic, so re-running persist_findings inserts nothing new."""
    return uuid.uuid5(_FINDING_NAMESPACE, f"{run_id}:{requirement_key}")


def run_config(settings: Settings, version: PolicyVersion, mode: ExecutionMode) -> dict[str, Any]:
    """Everything that determines a run's output besides its inputs (hashed on the run)."""
    return {
        "pipeline_version": PIPELINE_VERSION,
        "execution_mode": mode.value,
        "model": settings.llm_model if mode is ExecutionMode.LLM else DEMO_MODEL_ID,
        "effort": settings.llm_effort if mode is ExecutionMode.LLM else None,
        "policy_config_hash": version.config_hash,
    }


# ------------------------------------------------------------------ events and stages


def record_event(
    session: Session,
    run_id: uuid.UUID,
    stage: RunStage | None,
    event_type: RunEventType,
    detail: dict[str, Any] | None = None,
) -> None:
    session.add(
        RunEvent(
            run_id=run_id,
            stage=stage.value if stage else None,
            event_type=event_type,
            detail=detail or {},
        )
    )


def begin_stage(sf: SessionFactory, run_id: uuid.UUID, stage: RunStage) -> None:
    with sf.begin() as session:
        run = _run_for_update(session, run_id)
        run.stage = stage
        record_event(session, run_id, stage, RunEventType.STAGE_STARTED)


def end_stage(
    session: Session, run_id: uuid.UUID, stage: RunStage, detail: dict[str, Any] | None = None
) -> None:
    record_event(session, run_id, stage, RunEventType.STAGE_COMPLETED, detail)


def _run_for_update(session: Session, run_id: uuid.UUID) -> AnalysisRun:
    run = session.get(AnalysisRun, run_id, with_for_update=True)
    if run is None:
        raise AppError(ErrorCode.NOT_FOUND, "Run not found.")
    return run


# ------------------------------------------------------------------ API side


@dataclass(frozen=True)
class CreatedRun:
    run: AnalysisRun
    job: WorkflowJob
    created: bool  # False when the idempotency key matched an existing start job


def create_run(
    session: Session,
    settings: Settings,
    case_id: uuid.UUID,
    *,
    idempotency_key: str | None = None,
) -> CreatedRun:
    """A run, its immutable manifest (FR-23) and a start job, committed together."""
    if idempotency_key:
        existing = session.scalar(
            select(WorkflowJob).where(WorkflowJob.idempotency_key == idempotency_key)
        )
        if existing is not None:
            run = session.get(AnalysisRun, existing.run_id)
            if run is None or run.case_id != case_id:
                raise AppError(ErrorCode.RUN_CONFLICT, "Idempotency key used for another case.")
            return CreatedRun(run=run, job=existing, created=False)

    case = session.get(Case, case_id)
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "Case not found.")
    version = policies.get_version(session, case.policy_version_id)
    if version.review_status is not PolicyReviewStatus.CONFIRMED:
        raise AppError(
            ErrorCode.POLICY_UNCONFIRMED,
            "The case's policy version is not confirmed; a reviewer must confirm it first.",
        )
    if case.scope_status is not ScopeStatus.SUPPORTED:
        raise AppError(
            ErrorCode.SCOPE_UNSUPPORTED,
            f"The pathway {case.selected_pathway.value} is outside the supported scope of "
            "this policy version.",
        )
    documents = list(
        session.scalars(
            select(Document)
            .where(Document.case_id == case_id)
            .order_by(Document.created_at, Document.original_filename, Document.id)
        )
    )
    if not documents:
        raise AppError(ErrorCode.VALIDATION, "Upload at least one document before analysis.")

    mode = ExecutionMode(settings.execution_mode)
    run_id = uuid.uuid4()
    config = run_config(settings, version, mode)
    run = AnalysisRun(
        id=run_id,
        case_id=case.id,
        policy_version_id=version.id,
        selected_pathway=case.selected_pathway,
        case_snapshot={
            "synthetic_patient_ref": case.synthetic_patient_ref,
            "procedure": case.procedure.value,
            "laterality": case.laterality.value,
            "request_date": case.request_date.isoformat(),
            "selected_pathway": case.selected_pathway.value,
        },
        thread_id=str(run_id),
        status=RunStatus.QUEUED,
        review_status=RunReviewStatus.UNREVIEWED,
        execution_mode=mode,
        pipeline_version=PIPELINE_VERSION,
        config_hash=_sha256_json(config),
        usage={},
        completeness={},
    )
    # Every statement that can hit the one-active-run index sits inside the try: the
    # flushes raise the IntegrityError before commit does.
    try:
        session.add(run)
        session.flush()
        for ordinal, doc in enumerate(documents):
            session.add(
                RunDocument(
                    run_id=run_id,
                    case_id=case.id,
                    document_id=doc.id,
                    sha256=doc.sha256,
                    extraction_version=doc.extraction_version,
                    ordinal=ordinal,
                    processing_status=doc.processing_status,
                    error_code=doc.error_code.value if doc.error_code else None,
                )
            )
        job = jobs.enqueue_job(
            session,
            run_id,
            JobAction.START,
            idempotency_key=idempotency_key or f"start:{run_id}",
            payload={},
        )
        record_event(session, run_id, None, RunEventType.STAGE_COMPLETED, {"event": "queued"})
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if "one_active_per_case" in str(exc.orig):
            raise AppError(
                ErrorCode.RUN_CONFLICT, "This case already has a run in progress."
            ) from None
        raise
    return CreatedRun(run=run, job=job, created=True)


def get_run(session: Session, run_id: uuid.UUID) -> AnalysisRun:
    run = session.get(AnalysisRun, run_id)
    if run is None:
        raise AppError(ErrorCode.NOT_FOUND, "Run not found.")
    return run


def list_runs(session: Session, case_id: uuid.UUID) -> list[AnalysisRun]:
    if session.get(Case, case_id) is None:
        raise AppError(ErrorCode.NOT_FOUND, "Case not found.")
    stmt = (
        select(AnalysisRun)
        .where(AnalysisRun.case_id == case_id)
        .order_by(AnalysisRun.created_at.desc(), AnalysisRun.id)
    )
    return list(session.scalars(stmt))


def list_all_runs(
    session: Session,
    *,
    limit: int,
    offset: int,
    status: RunStatus | None = None,
    review_status: RunReviewStatus | None = None,
    case_id: uuid.UUID | None = None,
) -> tuple[list[tuple[AnalysisRun, str]], int]:
    """Runs across cases, newest first, with each case's synthetic ref."""
    conditions = []
    if status is not None:
        conditions.append(AnalysisRun.status == status)
    if review_status is not None:
        conditions.append(AnalysisRun.review_status == review_status)
    if case_id is not None:
        conditions.append(AnalysisRun.case_id == case_id)
    total = session.scalar(select(func.count()).select_from(AnalysisRun).where(*conditions)) or 0
    stmt = (
        select(AnalysisRun, Case.synthetic_patient_ref)
        .join(Case, Case.id == AnalysisRun.case_id)
        .where(*conditions)
        .order_by(AnalysisRun.created_at.desc(), AnalysisRun.id)
        .limit(limit)
        .offset(offset)
    )
    return [(run, ref) for run, ref in session.execute(stmt)], total


def get_events(session: Session, run_id: uuid.UUID) -> list[RunEvent]:
    stmt = select(RunEvent).where(RunEvent.run_id == run_id).order_by(RunEvent.id)
    return list(session.scalars(stmt))


def get_manifest(session: Session, run_id: uuid.UUID) -> list[tuple[RunDocument, Document]]:
    stmt = (
        select(RunDocument, Document)
        .join(Document, Document.id == RunDocument.document_id)
        .where(RunDocument.run_id == run_id)
        .order_by(RunDocument.ordinal)
    )
    return [(rd, d) for rd, d in session.execute(stmt).all()]


def get_facts(session: Session, run_id: uuid.UUID) -> list[ExtractedFact]:
    stmt = (
        select(ExtractedFact)
        .where(ExtractedFact.run_id == run_id)
        .order_by(ExtractedFact.extraction_attempt, ExtractedFact.item_index, ExtractedFact.id)
    )
    return list(session.scalars(stmt))


def get_findings(
    session: Session, run_id: uuid.UUID
) -> list[tuple[FindingRow, list[FindingEvidence]]]:
    """Findings in policy order (depth-first, as evaluated), each with its evidence links."""
    rows = list(
        session.execute(
            select(FindingRow, PolicyRequirement.ordinal)
            .join(PolicyRequirement, PolicyRequirement.id == FindingRow.requirement_id)
            .where(FindingRow.run_id == run_id)
            .order_by(PolicyRequirement.ordinal)
        ).all()
    )
    evidence = list(
        session.scalars(select(FindingEvidence).where(FindingEvidence.run_id == run_id))
    )
    by_finding: dict[uuid.UUID, list[FindingEvidence]] = {}
    for link in evidence:
        by_finding.setdefault(link.finding_id, []).append(link)
    return [(f, by_finding.get(f.id, [])) for f, _ in rows]


# ------------------------------------------------------------------ node: validate_case


def validate_case(sf: SessionFactory, settings: Settings, run_id: uuid.UUID) -> list[StageError]:
    """Deterministic checks; problems become errors that route the run to terminate_run."""
    stage = RunStage.VALIDATE_CASE
    errors: list[StageError] = []
    with sf.begin() as session:
        run = _run_for_update(session, run_id)
        run.status = RunStatus.RUNNING
        run.stage = stage
        if run.started_at is None:
            run.started_at = _now()
        version = session.get(PolicyVersion, run.policy_version_id)
        assert version is not None  # noqa: S101 - FK guarantees it

        def fail(code: RunErrorCode, detail: str) -> None:
            errors.append({"stage": stage.value, "code": code.value, "detail": detail})

        if version.review_status is not PolicyReviewStatus.CONFIRMED:
            fail(RunErrorCode.POLICY_UNCONFIRMED, "The policy version is not confirmed.")
        supported = set(version.scope.get("supported_pathways", []))
        if run.selected_pathway.value not in supported:
            fail(
                RunErrorCode.SCOPE_UNSUPPORTED,
                f"Pathway {run.selected_pathway.value} is not supported by this policy version.",
            )
        pages, chars = _manifest_size(session, run_id)
        if pages > settings.max_pdf_pages_per_run:
            fail(
                RunErrorCode.LIMIT_EXCEEDED,
                f"The packet has {pages} PDF pages; the limit is {settings.max_pdf_pages_per_run}.",
            )
        if chars > settings.max_chars_per_run:
            fail(
                RunErrorCode.LIMIT_EXCEEDED,
                f"The packet has {chars} characters of text; the limit is "
                f"{settings.max_chars_per_run}.",
            )
        record_event(session, run_id, stage, RunEventType.STAGE_STARTED)
        end_stage(session, run_id, stage, {"errors": [e["code"] for e in errors]})
    return errors


def _manifest_size(session: Session, run_id: uuid.UUID) -> tuple[int, int]:
    pages = session.scalar(
        select(func.coalesce(func.sum(Document.page_count), 0))
        .join(RunDocument, RunDocument.document_id == Document.id)
        .where(RunDocument.run_id == run_id)
    )
    chars = session.scalar(
        select(func.coalesce(func.sum(func.length(DocumentSegment.canonical_text)), 0))
        .join(RunDocument, RunDocument.document_id == DocumentSegment.document_id)
        .where(
            RunDocument.run_id == run_id,
            DocumentSegment.extraction_version == RunDocument.extraction_version,
        )
    )
    return int(pages or 0), int(chars or 0)


# ------------------------------------------------------------------ node: extract_documents


def extract_documents(sf: SessionFactory, run_id: uuid.UUID) -> tuple[list[str], list[str]]:
    """Coverage map (FR-12, FR-19): which manifest documents can be read, and their warnings.

    Text was extracted at upload, from immutable inputs, so this only records coverage.
    """
    stage = RunStage.EXTRACT_DOCUMENTS
    begin_stage(sf, run_id, stage)
    with sf.begin() as session:
        run = _run_for_update(session, run_id)
        readable: list[str] = []
        unreadable: list[dict[str, Any]] = []
        warnings: list[dict[str, Any]] = []
        for rd, doc in get_manifest(session, run_id):
            if rd.processing_status is ProcessingStatus.PROCESSED:
                readable.append(str(doc.id))
            else:
                unreadable.append(
                    {
                        "document_id": str(doc.id),
                        "filename": doc.original_filename,
                        "error_code": rd.error_code,
                    }
                )
            for warning in doc.warnings or []:
                warnings.append(
                    {
                        "document_id": str(doc.id),
                        "filename": doc.original_filename,
                        "kind": warning.get("kind"),
                    }
                )
        run.completeness = {
            **(run.completeness or {}),
            "documents_total": len(readable) + len(unreadable),
            "documents_readable": len(readable),
            "unreadable_documents": unreadable,
            "document_warnings": warnings,
        }
        for warning in warnings:
            record_event(session, run_id, stage, RunEventType.WARNING, warning)
        end_stage(
            session, run_id, stage, {"readable": len(readable), "unreadable": len(unreadable)}
        )
    return readable, [u["document_id"] for u in unreadable]


# ------------------------------------------------------------------ node: extract_facts


def extract_facts(
    sf: SessionFactory,
    extractor: FactExtractor,
    run_id: uuid.UUID,
    *,
    readable_document_ids: Sequence[str],
    attempt: int,
    invalid_fact_ids: Sequence[str] = (),
) -> None:
    """Ask the extractor for facts and store them as `pending`.

    Idempotent: facts are keyed by (run, call key, item index), and the call key is
    deterministic for the same input, so a re-run inserts nothing new.
    """
    stage = RunStage.EXTRACT_FACTS
    begin_stage(sf, run_id, stage)
    with sf() as session:
        documents, markers = _extraction_input(session, run_id, readable_document_ids)
        feedback = _feedback(session, invalid_fact_ids)

    request = ExtractionRequest(documents=documents, attempt=attempt, feedback=feedback)
    started = time.monotonic()
    try:
        result = extractor.extract(request)
    except ExtractionError as exc:
        with sf.begin() as session:
            record_event(session, run_id, stage, RunEventType.ERROR, {"code": exc.code.value})
        raise
    elapsed_ms = int((time.monotonic() - started) * 1000)

    with sf.begin() as session:
        run = _run_for_update(session, run_id)
        rows = []
        for index, fact in enumerate(result.facts):
            resolved = markers.get(fact.segment_id)
            rows.append(
                {
                    "id": uuid.uuid4(),
                    "run_id": run_id,
                    "document_id": resolved[1] if resolved else None,
                    "segment_id": resolved[0] if resolved else None,
                    "segment_ref": fact.segment_id[:64],
                    "fact_type": fact.fact_type,
                    "value": fact.model_dump(mode="json"),
                    "event_date": fact.event_date,
                    "duration_days": fact.duration.min_days if fact.duration else None,
                    "laterality": fact.laterality,
                    "negated": fact.negated,
                    "temporal_state": fact.temporal_state,
                    "quote": fact.quote,
                    # A citation that resolves to no segment of this run's manifest is
                    # stored as invalid_reference at once: the DB requires a document and
                    # segment for every other status (and FKs keep them in this run).
                    "validation_status": (
                        ValidationStatus.PENDING if resolved else ValidationStatus.INVALID_REFERENCE
                    ),
                    "validation_detail": None if resolved else "segment not in this run",
                    "source_call_key": result.call_key,
                    "item_index": index,
                    "extraction_attempt": attempt,
                }
            )
        if rows:
            session.execute(
                insert(ExtractedFact)
                .values(rows)
                .on_conflict_do_nothing(index_elements=["run_id", "source_call_key", "item_index"])
            )
        run.model_id = result.model_id
        run.prompt_version = result.prompt_version
        calls = dict((run.usage or {}).get("calls", {}))
        calls[result.call_key] = {
            **result.usage,
            "cache_hit": result.cache_hit,
            "duration_ms": result.duration_ms or elapsed_ms,
            "attempt": attempt,
        }
        run.usage = {**(run.usage or {}), "calls": calls, **_usage_totals(calls)}
        record_event(
            session,
            run_id,
            stage,
            RunEventType.LLM_CALL,
            {
                "model_id": result.model_id,
                "attempt": attempt,
                "facts": len(result.facts),
                "cache_hit": result.cache_hit,
                "duration_ms": result.duration_ms or elapsed_ms,
                "usage": result.usage,
            },
        )
        if attempt > 0:
            record_event(
                session,
                run_id,
                stage,
                RunEventType.RETRY,
                {"reason": "invalid_citations", "feedback_items": len(feedback)},
            )
        end_stage(session, run_id, stage, {"facts": len(result.facts), "attempt": attempt})


def _usage_totals(calls: dict[str, dict[str, Any]]) -> dict[str, int]:
    totals: dict[str, int] = {"input_tokens": 0, "output_tokens": 0, "llm_calls": len(calls)}
    for call in calls.values():
        totals["input_tokens"] += int(call.get("input_tokens", 0) or 0)
        totals["output_tokens"] += int(call.get("output_tokens", 0) or 0)
    return totals


def _extraction_input(
    session: Session, run_id: uuid.UUID, readable_document_ids: Sequence[str]
) -> tuple[tuple[DocumentInput, ...], dict[str, tuple[uuid.UUID, uuid.UUID]]]:
    """Readable manifest documents as marked segments, and marker -> (segment, document)."""
    wanted = {uuid.UUID(d) for d in readable_document_ids}
    documents: list[DocumentInput] = []
    markers: dict[str, tuple[uuid.UUID, uuid.UUID]] = {}
    for rd, doc in get_manifest(session, run_id):
        if doc.id not in wanted:
            continue
        segments = session.scalars(
            select(DocumentSegment)
            .where(
                DocumentSegment.document_id == doc.id,
                DocumentSegment.extraction_version == rd.extraction_version,
            )
            .order_by(DocumentSegment.ordinal)
        )
        inputs: list[SegmentInput] = []
        for seg in segments:
            marker = segment_marker(seg.id)
            if marker in markers:
                raise ExtractionError(
                    RunErrorCode.INTERNAL, "Two segments in one run share a marker."
                )
            markers[marker] = (seg.id, doc.id)
            inputs.append(
                SegmentInput(
                    marker=marker,
                    text=seg.canonical_text,
                    page_number=seg.page_number,
                    doc_char_start=seg.doc_char_start,
                    doc_char_end=seg.doc_char_end,
                )
            )
        documents.append(
            DocumentInput(
                document_id=str(doc.id),
                sha256=doc.sha256,
                filename=doc.original_filename,
                segments=tuple(inputs),
            )
        )
    return tuple(documents), markers


def _feedback(session: Session, invalid_fact_ids: Sequence[str]) -> tuple[FeedbackItem, ...]:
    if not invalid_fact_ids:
        return ()
    ids = [uuid.UUID(i) for i in invalid_fact_ids]
    facts = session.scalars(
        select(ExtractedFact).where(ExtractedFact.id.in_(ids)).order_by(ExtractedFact.item_index)
    )
    return tuple(
        FeedbackItem(segment_ref=f.segment_ref, quote=f.quote, problem=f.validation_status.value)
        for f in facts
    )


# ------------------------------------------------------------------ node: validate_evidence


def validate_evidence(sf: SessionFactory, run_id: uuid.UUID) -> tuple[list[str], list[str]]:
    """Validate every pending fact (FR-13, plan §5.6); returns (all valid, invalid this pass).

    Only pending rows change, then they are frozen by a trigger, so a re-run is a no-op.
    """
    stage = RunStage.VALIDATE_EVIDENCE
    begin_stage(sf, run_id, stage)
    with sf.begin() as session:
        _run_for_update(session, run_id)  # serializes concurrent re-runs
        pending = list(
            session.scalars(
                select(ExtractedFact)
                .where(
                    ExtractedFact.run_id == run_id,
                    ExtractedFact.validation_status == ValidationStatus.PENDING,
                )
                .order_by(ExtractedFact.extraction_attempt, ExtractedFact.item_index)
            )
        )
        order = {rd.document_id: rd.ordinal for rd, _ in get_manifest(session, run_id)}
        segments = _segments_by_id(session, [f.segment_id for f in pending if f.segment_id])

        results: list[tuple[ExtractedFact, ValidationResult]] = []
        for row in pending:
            fact = FactLLM.model_validate(row.value)
            seg = segments.get(row.segment_id) if row.segment_id else None
            # The segment was resolved from the fact's own marker, so the IDs agree.
            text = (
                SegmentText(
                    segment_id=fact.segment_id,
                    document_id=str(seg.document_id),
                    text=seg.canonical_text,
                )
                if seg is not None
                else None
            )
            results.append((row, validate_fact(fact, text)))

        def sort_key(item: tuple[ExtractedFact, ValidationResult]) -> tuple[Any, ...]:
            row, res = item
            seg = segments.get(row.segment_id) if row.segment_id else None
            return (
                order.get(row.document_id, 1 << 30) if row.document_id else 1 << 30,
                seg.ordinal if seg else 0,
                res.char_start or 0,
                row.extraction_attempt,
                row.item_index,
            )

        next_ref = _next_ref_number(session, run_id)
        for row, res in sorted(results, key=sort_key):
            fact = res.fact
            row.value = fact.model_dump(mode="json")
            row.quote = fact.quote
            row.event_date = fact.event_date
            row.duration_days = fact.duration.min_days if fact.duration else None
            row.laterality = fact.laterality
            row.char_start = res.char_start
            row.char_end = res.char_end
            row.quote_match = res.quote_match
            row.match_count = res.match_count
            row.ambiguity = list(res.ambiguity)
            row.validation_detail = res.detail
            row.validation_status = res.status
            if res.status is ValidationStatus.VALID:
                row.ref = f"F{next_ref}"
                next_ref += 1
        session.flush()

        # Feedback for the one re-extraction: the invalid facts of the latest attempt,
        # including unresolved citations that were rejected when they were stored.
        latest = session.scalar(
            select(func.max(ExtractedFact.extraction_attempt)).where(ExtractedFact.run_id == run_id)
        )
        invalid = [
            str(i)
            for i in session.scalars(
                select(ExtractedFact.id)
                .where(
                    ExtractedFact.run_id == run_id,
                    ExtractedFact.extraction_attempt == latest,
                    ExtractedFact.validation_status.not_in(
                        [ValidationStatus.VALID, ValidationStatus.PENDING]
                    ),
                )
                .order_by(ExtractedFact.item_index)
            )
        ]

        stats = summarize(r for _, r in results)
        valid_ids = [
            str(i)
            for i in session.scalars(
                select(ExtractedFact.id).where(
                    ExtractedFact.run_id == run_id,
                    ExtractedFact.validation_status == ValidationStatus.VALID,
                )
            )
        ]
        detail = {
            "validated": len(results),
            "exact": stats.exact,
            "fuzzy": stats.fuzzy,
            "not_found": stats.not_found,
            "invalid_reference": stats.invalid_reference,
            "invalid_latest_attempt": len(invalid),
        }
        if invalid:
            record_event(
                session, run_id, stage, RunEventType.WARNING, {"invalid_facts": len(invalid)}
            )
        end_stage(session, run_id, stage, detail)
    return valid_ids, invalid


def _segments_by_id(session: Session, ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, DocumentSegment]:
    if not ids:
        return {}
    rows = session.scalars(select(DocumentSegment).where(DocumentSegment.id.in_(set(ids))))
    return {s.id: s for s in rows}


def _next_ref_number(session: Session, run_id: uuid.UUID) -> int:
    refs = session.scalars(
        select(ExtractedFact.ref).where(
            ExtractedFact.run_id == run_id, ExtractedFact.ref.is_not(None)
        )
    )
    numbers = [int(r[1:]) for r in refs if r and r[1:].isdigit()]
    return max(numbers, default=0) + 1


# ------------------------------------------------------------------ node: evaluate_requirements


@dataclass(frozen=True)
class EvaluationInputs:
    policy: Policy
    facts: tuple[Fact, ...]
    case: CaseContext
    coverage: Coverage


def evaluation_inputs(sf: SessionFactory, run_id: uuid.UUID) -> EvaluationInputs:
    begin_stage(sf, run_id, RunStage.EVALUATE_REQUIREMENTS)
    with sf() as session:
        run = get_run(session, run_id)
        version = policies.get_version(session, run.policy_version_id)
        rows = session.scalars(
            select(ExtractedFact)
            .where(
                ExtractedFact.run_id == run_id,
                ExtractedFact.validation_status == ValidationStatus.VALID,
            )
            .order_by(ExtractedFact.ref)
        )
        facts = tuple(
            Fact.model_validate(
                {**row.value, "fact_id": row.ref, "document_id": str(row.document_id)}
            )
            for row in rows
        )
        snapshot = run.case_snapshot
        unreadable = (run.completeness or {}).get("unreadable_documents", [])
        return EvaluationInputs(
            policy=policies.load_policy(version),
            facts=facts,
            case=CaseContext(
                pathway=Pathway(snapshot["selected_pathway"]),
                laterality=Laterality(snapshot["laterality"]),
                request_date=datetime.fromisoformat(snapshot["request_date"]).date(),
            ),
            coverage=Coverage(unreadable_documents=tuple(u["filename"] for u in unreadable)),
        )


def end_evaluation(sf: SessionFactory, run_id: uuid.UUID, statuses: Sequence[str]) -> None:
    """Close the evaluate_requirements stage (FR-28) with counts by status."""
    counts: dict[str, int] = {}
    for status in statuses:
        counts[status] = counts.get(status, 0) + 1
    with sf.begin() as session:
        end_stage(session, run_id, RunStage.EVALUATE_REQUIREMENTS, {"findings": counts})


# ------------------------------------------------------------------ node: persist_findings


def persist_findings(
    sf: SessionFactory, run_id: uuid.UUID, findings: Sequence[ComputedFinding]
) -> None:
    """Original findings and evidence, then `awaiting_review`, in one transaction."""
    stage = RunStage.PERSIST_FINDINGS
    begin_stage(sf, run_id, stage)
    with sf.begin() as session:
        run = _run_for_update(session, run_id)
        requirements = {
            r.key: r.id for r in policies.get_requirements(session, run.policy_version_id)
        }
        facts = {
            f.ref: f.id
            for f in session.scalars(
                select(ExtractedFact).where(
                    ExtractedFact.run_id == run_id, ExtractedFact.ref.is_not(None)
                )
            )
        }
        finding_rows: list[dict[str, Any]] = []
        evidence_rows: list[dict[str, Any]] = []
        for item in findings:
            fid = finding_id(run_id, item["requirement_id"])
            finding_rows.append(
                {
                    "id": fid,
                    "run_id": run_id,
                    "policy_version_id": run.policy_version_id,
                    "requirement_id": requirements[item["requirement_id"]],
                    "requirement_key": item["requirement_id"],
                    "status": Status(item["status"]),
                    "explanation": item["explanation"],
                    "clarification_question": item["clarification_question"],
                    "calculation_details": item["calculation"],
                }
            )
            for relationship, refs in (
                (EvidenceRelationship.SUPPORTS, item["supports"]),
                (EvidenceRelationship.CONTRADICTS, item["contradicts"]),
                (EvidenceRelationship.CONTEXTUAL, item["contextual"]),
            ):
                for ref in refs:
                    evidence_rows.append(
                        {
                            "finding_id": fid,
                            "fact_id": facts[ref],
                            "run_id": run_id,
                            "relationship": relationship,
                        }
                    )
        if finding_rows:
            session.execute(
                insert(FindingRow)
                .values(finding_rows)
                .on_conflict_do_nothing(index_elements=["run_id", "requirement_id"])
            )
        if evidence_rows:
            session.execute(
                insert(FindingEvidence)
                .values(evidence_rows)
                .on_conflict_do_nothing(index_elements=["finding_id", "fact_id"])
            )
        counts = session.execute(
            select(ExtractedFact.validation_status, func.count())
            .where(ExtractedFact.run_id == run_id)
            .group_by(ExtractedFact.validation_status)
        ).all()
        by_status = {status.value: n for status, n in counts}
        invalid = sum(n for s, n in by_status.items() if s != ValidationStatus.VALID.value)
        run.completeness = {
            **(run.completeness or {}),
            "facts_valid": by_status.get(ValidationStatus.VALID.value, 0),
            "facts_invalid": invalid,
            "facts_by_status": by_status,
        }
        run.status = RunStatus.AWAITING_REVIEW
        end_stage(session, run_id, stage, {"findings": len(finding_rows)})


# ------------------------------------------------------------------ terminal states


def terminate_run(
    sf: SessionFactory,
    run_id: uuid.UUID,
    errors: Sequence[StageError],
    review: dict[str, Any] | None,
) -> RunStatus:
    stage = RunStage.TERMINATE_RUN
    with sf.begin() as session:
        run = _run_for_update(session, run_id)
        run.stage = stage
        if review and review.get("intent") == "cancel":
            run.status = RunStatus.CANCELLED
        else:
            run.status = RunStatus.FAILED
            first = errors[0] if errors else None
            run.error_code = RunErrorCode(first["code"]) if first else RunErrorCode.INTERNAL
            run.error_detail = "; ".join(e["detail"] for e in errors)[:2000] or None
        run.completed_at = run.completed_at or _now()
        record_event(
            session,
            run_id,
            stage,
            RunEventType.STAGE_COMPLETED,
            {"status": run.status.value, "errors": [e["code"] for e in errors]},
        )
        return run.status


def mark_failed(sf: SessionFactory, run_id: uuid.UUID, code: RunErrorCode, detail: str) -> None:
    """The worker's exit for exceptions that escaped the graph (plan §5.3, last paragraph)."""
    with sf.begin() as session:
        run = _run_for_update(session, run_id)
        if run.status in (RunStatus.COMPLETED, RunStatus.CANCELLED):
            return
        run.status = RunStatus.FAILED
        run.error_code = code
        run.error_detail = detail[:2000]
        run.completed_at = _now()
        record_event(
            session,
            run_id,
            run.stage,
            RunEventType.ERROR,
            {"code": code.value, "stage": run.stage.value if run.stage else None},
        )
