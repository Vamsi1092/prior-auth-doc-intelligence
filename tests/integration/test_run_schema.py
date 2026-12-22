"""Run tables (revision 0002): isolation invariants (plan §4.4) and immutability (§4.5).

Every rejection here comes from the database itself, not from application code.
"""

import uuid
from dataclasses import dataclass
from datetime import date

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from priorauth.db.models import (
    AnalysisRun,
    Document,
    DocumentSegment,
    ExtractedFact,
    FindingEvidence,
    FindingRow,
    PolicyRequirement,
    RunDocument,
    RunEvent,
)
from priorauth.domain.enums import (
    CaseLaterality,
    EvidenceRelationship,
    ExecutionMode,
    FactType,
    JobAction,
    Laterality,
    Pathway,
    Procedure,
    ProcessingStatus,
    QuoteMatch,
    RunEventType,
    RunReviewStatus,
    RunStatus,
    Status,
    TemporalState,
    ValidationStatus,
)
from priorauth.services import policies
from priorauth.services.cases import NewCase, create_case
from priorauth.services.jobs import enqueue_job
from tests.builders import demo_policy

pytestmark = pytest.mark.integration


@dataclass(frozen=True)
class CaseDoc:
    case_id: uuid.UUID
    document_id: uuid.UUID
    segment_id: uuid.UUID


@dataclass(frozen=True)
class World:
    policy_id: uuid.UUID
    a: CaseDoc  # the run's case
    b: CaseDoc  # another case


def _case_with_document(
    session_factory: sessionmaker[Session], policy_id: uuid.UUID, ref: str
) -> CaseDoc:
    with session_factory() as session:
        case = create_case(
            session,
            NewCase(
                synthetic_patient_ref=ref,
                procedure=Procedure.KNEE_MRI,
                laterality=CaseLaterality.LEFT,
                request_date=date(2026, 11, 3),
                selected_pathway=Pathway.NON_INJURY_PERSISTENT_PAIN,
                policy_version_id=policy_id,
            ),
        )
        doc_id, seg_id = uuid.uuid4(), uuid.uuid4()
        with session.begin():
            session.add(
                Document(
                    id=doc_id,
                    case_id=case.id,
                    original_filename="note.txt",
                    storage_key=f"k/{doc_id}",
                    sha256=uuid.uuid4().hex * 2,
                    media_type="text/plain",
                    size_bytes=10,
                    processing_status=ProcessingStatus.PROCESSED,
                    extraction_version="v1",
                    warnings=[],
                )
            )
            session.flush()
            session.add(
                DocumentSegment(
                    id=seg_id,
                    document_id=doc_id,
                    extraction_version="v1",
                    ordinal=0,
                    canonical_text="left knee pain for 8 weeks",
                    doc_char_start=0,
                    doc_char_end=26,
                    text_hash="0" * 64,
                )
            )
        return CaseDoc(case.id, doc_id, seg_id)


@pytest.fixture
def world(session_factory: sessionmaker[Session], confirmed_policy_id: str) -> World:
    policy_id = uuid.UUID(confirmed_policy_id)
    return World(
        policy_id=policy_id,
        a=_case_with_document(session_factory, policy_id, "SYN-RUN-A"),
        b=_case_with_document(session_factory, policy_id, "SYN-RUN-B"),
    )


def _run(case_id: uuid.UUID, policy_id: uuid.UUID, **overrides: object) -> AnalysisRun:
    fields: dict[str, object] = {
        "id": uuid.uuid4(),
        "case_id": case_id,
        "policy_version_id": policy_id,
        "selected_pathway": Pathway.NON_INJURY_PERSISTENT_PAIN,
        "case_snapshot": {"laterality": "left"},
        "thread_id": uuid.uuid4().hex,
        "status": RunStatus.QUEUED,
        "review_status": RunReviewStatus.UNREVIEWED,
        "execution_mode": ExecutionMode.DEMO,
        "pipeline_version": "test-1",
        "config_hash": "0" * 64,
    }
    fields.update(overrides)
    return AnalysisRun(**fields)


def _manifest(run_id: uuid.UUID, cd: CaseDoc, *, case_id: uuid.UUID | None = None) -> RunDocument:
    return RunDocument(
        run_id=run_id,
        case_id=case_id or cd.case_id,
        document_id=cd.document_id,
        sha256="0" * 64,
        extraction_version="v1",
        ordinal=0,
        processing_status=ProcessingStatus.PROCESSED,
    )


def _fact(
    run_id: uuid.UUID,
    document_id: uuid.UUID | None,
    segment_id: uuid.UUID | None,
    *,
    item_index: int = 0,
    status: ValidationStatus = ValidationStatus.PENDING,
) -> ExtractedFact:
    return ExtractedFact(
        id=uuid.uuid4(),
        run_id=run_id,
        document_id=document_id,
        segment_id=segment_id,
        segment_ref="S1",
        fact_type=FactType.SYMPTOM,
        value={"description": "left knee pain"},
        laterality=Laterality.LEFT,
        negated=False,
        temporal_state=TemporalState.ONGOING,
        quote="left knee pain",
        validation_status=status,
        source_call_key="call-1",
        item_index=item_index,
    )


def _requirement(session: Session, policy_id: uuid.UUID) -> PolicyRequirement:
    return session.scalars(
        select(PolicyRequirement)
        .where(PolicyRequirement.policy_version_id == policy_id)
        .order_by(PolicyRequirement.ordinal)
    ).first()  # type: ignore[return-value]


def _finding(run: AnalysisRun, req: PolicyRequirement, policy_id: uuid.UUID) -> FindingRow:
    return FindingRow(
        id=uuid.uuid4(),
        run_id=run.id,
        policy_version_id=policy_id,
        requirement_id=req.id,
        requirement_key=req.key,
        status=Status.SUPPORTED,
        explanation="documented",
        calculation_details={},
    )


@dataclass(frozen=True)
class Persisted:
    run_id: uuid.UUID
    fact_id: uuid.UUID
    finding_id: uuid.UUID


def _persist_happy_path(session_factory: sessionmaker[Session], w: World) -> Persisted:
    with session_factory() as session, session.begin():
        run = _run(w.a.case_id, w.policy_id)
        session.add(run)
        session.flush()
        session.add(_manifest(run.id, w.a))
        session.flush()
        fact = _fact(run.id, w.a.document_id, w.a.segment_id)
        session.add(fact)
        req = _requirement(session, w.policy_id)
        finding = _finding(run, req, w.policy_id)
        session.add(finding)
        session.flush()
        session.add(
            FindingEvidence(
                finding_id=finding.id,
                fact_id=fact.id,
                run_id=run.id,
                relationship=EvidenceRelationship.SUPPORTS,
            )
        )
        session.add(RunEvent(run_id=run.id, event_type=RunEventType.STAGE_STARTED))
        return Persisted(run.id, fact.id, finding.id)


# ---------------------------------------------------------------- happy path


def test_run_manifest_facts_findings_and_evidence_persist(
    session_factory: sessionmaker[Session], world: World
) -> None:
    ids = _persist_happy_path(session_factory, world)

    with session_factory() as session:
        run = session.get(AnalysisRun, ids.run_id)
        assert run is not None
        assert run.usage == {}
        assert run.updated_at is not None
        evidence = session.scalars(select(FindingEvidence)).one()
        assert (evidence.finding_id, evidence.fact_id) == (ids.finding_id, ids.fact_id)
        event = session.scalars(select(RunEvent)).one()
        assert event.id == 1


# ---------------------------------------------------------------- isolation (§4.4)


def test_manifest_cannot_include_a_document_from_another_case(
    session_factory: sessionmaker[Session], world: World
) -> None:
    with session_factory() as session, session.begin():
        run = _run(world.a.case_id, world.policy_id)
        session.add(run)
    # The document's case on the row is wrong for the run, or wrong for the document.
    for manifest in (
        _manifest(run.id, world.b, case_id=world.a.case_id),
        _manifest(run.id, world.b),
    ):
        with pytest.raises(IntegrityError), session_factory() as session, session.begin():
            session.add(manifest)


def test_fact_cannot_cite_a_document_outside_the_run_manifest(
    session_factory: sessionmaker[Session], world: World
) -> None:
    ids = _persist_happy_path(session_factory, world)
    with pytest.raises(IntegrityError), session_factory() as session, session.begin():
        session.add(_fact(ids.run_id, world.b.document_id, world.b.segment_id, item_index=1))


def test_fact_segment_must_belong_to_the_cited_document(
    session_factory: sessionmaker[Session], world: World
) -> None:
    ids = _persist_happy_path(session_factory, world)
    with pytest.raises(IntegrityError), session_factory() as session, session.begin():
        session.add(_fact(ids.run_id, world.a.document_id, world.b.segment_id, item_index=1))


def test_unresolved_reference_is_allowed_only_as_invalid_reference(
    session_factory: sessionmaker[Session], world: World
) -> None:
    ids = _persist_happy_path(session_factory, world)
    with session_factory() as session, session.begin():
        session.add(
            _fact(ids.run_id, None, None, item_index=1, status=ValidationStatus.INVALID_REFERENCE)
        )
    with (
        pytest.raises(IntegrityError, match="reference_resolved"),
        session_factory() as session,
        session.begin(),
    ):
        session.add(_fact(ids.run_id, None, None, item_index=2))


def test_valid_fact_must_carry_location_and_ref(
    session_factory: sessionmaker[Session], world: World
) -> None:
    ids = _persist_happy_path(session_factory, world)
    with (
        pytest.raises(IntegrityError, match="valid_is_located"),
        session_factory() as session,
        session.begin(),
    ):
        session.add(
            _fact(
                ids.run_id,
                world.a.document_id,
                world.a.segment_id,
                item_index=1,
                status=ValidationStatus.VALID,
            )
        )


def test_finding_cannot_reference_a_requirement_of_another_policy_version(
    session_factory: sessionmaker[Session], world: World
) -> None:
    ids = _persist_happy_path(session_factory, world)
    base = demo_policy()
    other = base.model_copy(update={"meta": base.meta.model_copy(update={"policy_id": "OTHER-1"})})
    with session_factory() as session:
        other_version = policies.import_policy(session, other, source_bytes=b"other")
    assert other_version.id != world.policy_id

    with session_factory() as session:
        foreign_req = _requirement(session, other_version.id)
        run = session.get(AnalysisRun, ids.run_id)
        assert run is not None
    # Claiming the run's version with a foreign requirement, or the requirement's version
    # with this run: both composite FKs refuse.
    for version_id in (world.policy_id, other_version.id):
        with pytest.raises(IntegrityError), session_factory() as session, session.begin():
            session.add(_finding(run, foreign_req, version_id))


def test_evidence_cannot_link_a_fact_from_another_run(
    session_factory: sessionmaker[Session], world: World
) -> None:
    first = _persist_happy_path(session_factory, world)
    with session_factory() as session, session.begin():
        run_b = _run(world.b.case_id, world.policy_id)
        session.add(run_b)
        session.flush()
        session.add(_manifest(run_b.id, world.b))
        session.flush()
        fact_b = _fact(run_b.id, world.b.document_id, world.b.segment_id)
        session.add(fact_b)

    for run_id in (first.run_id, run_b.id):
        with pytest.raises(IntegrityError), session_factory() as session, session.begin():
            session.add(
                FindingEvidence(
                    finding_id=first.finding_id,
                    fact_id=fact_b.id,
                    run_id=run_id,
                    relationship=EvidenceRelationship.SUPPORTS,
                )
            )


# ---------------------------------------------------------------- immutability (§4.5)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE run_documents SET sha256 = repeat('1', 64)",
        "DELETE FROM run_documents",
        "UPDATE findings SET status = 'not_found'",
        "DELETE FROM findings",
        "UPDATE finding_evidence SET relationship = 'contradicts'",
        "DELETE FROM finding_evidence",
        "DELETE FROM extracted_facts",
        "DELETE FROM analysis_runs",
    ],
)
def test_run_records_cannot_be_changed(
    engine: Engine, session_factory: sessionmaker[Session], world: World, statement: str
) -> None:
    _persist_happy_path(session_factory, world)
    with pytest.raises(DBAPIError, match="IMMUTABLE"), engine.begin() as conn:
        conn.execute(text(statement))


def test_fact_is_updatable_while_pending_and_frozen_once_valid(
    engine: Engine, session_factory: sessionmaker[Session], world: World
) -> None:
    ids = _persist_happy_path(session_factory, world)
    with session_factory() as session, session.begin():
        fact = session.get(ExtractedFact, ids.fact_id)
        assert fact is not None
        fact.validation_status = ValidationStatus.VALID
        fact.char_start, fact.char_end = 0, 14
        fact.quote_match = QuoteMatch.EXACT
        fact.match_count = 1
        fact.ref = "F1"

    with pytest.raises(DBAPIError, match="IMMUTABLE"), engine.begin() as conn:
        conn.execute(
            text("UPDATE extracted_facts SET validation_status = 'pending' WHERE id = :id"),
            {"id": ids.fact_id},
        )


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("thread_id", "'other-thread'"),
        ("case_snapshot", "'{}'::jsonb"),
        ("execution_mode", "'llm'"),
        ("pipeline_version", "'test-2'"),
        ("config_hash", "repeat('1', 64)"),
    ],
)
def test_run_identity_columns_cannot_change(
    engine: Engine, session_factory: sessionmaker[Session], world: World, column: str, value: str
) -> None:
    ids = _persist_happy_path(session_factory, world)
    with pytest.raises(DBAPIError, match="IMMUTABLE"), engine.begin() as conn:
        conn.execute(
            text(f"UPDATE analysis_runs SET {column} = {value} WHERE id = :id"),  # noqa: S608
            {"id": ids.run_id},
        )


def test_run_progress_columns_can_change(
    session_factory: sessionmaker[Session], world: World
) -> None:
    ids = _persist_happy_path(session_factory, world)
    with session_factory() as session, session.begin():
        run = session.get(AnalysisRun, ids.run_id)
        assert run is not None
        before = run.updated_at
        run.status = RunStatus.RUNNING
        run.usage = {"input_tokens": 10}
    with session_factory() as session:
        run = session.get(AnalysisRun, ids.run_id)
        assert run is not None
        assert run.status is RunStatus.RUNNING
        assert run.updated_at >= before


def test_failed_run_requires_an_error_code(
    session_factory: sessionmaker[Session], world: World
) -> None:
    with (
        pytest.raises(IntegrityError, match="failed_has_error_code"),
        session_factory() as session,
        session.begin(),
    ):
        session.add(_run(world.a.case_id, world.policy_id, status=RunStatus.FAILED))


# ---------------------------------------------------------------- single-active guards


def test_only_one_active_run_per_case(session_factory: sessionmaker[Session], world: World) -> None:
    with session_factory() as session, session.begin():
        session.add(_run(world.a.case_id, world.policy_id, status=RunStatus.COMPLETED))
        session.add(_run(world.a.case_id, world.policy_id, status=RunStatus.RUNNING))

    with (
        pytest.raises(IntegrityError, match="uq_analysis_runs_one_active_per_case"),
        session_factory() as session,
        session.begin(),
    ):
        session.add(_run(world.a.case_id, world.policy_id, status=RunStatus.QUEUED))


def test_only_one_active_job_per_run(session_factory: sessionmaker[Session], world: World) -> None:
    ids = _persist_happy_path(session_factory, world)
    with session_factory() as session, session.begin():
        enqueue_job(session, ids.run_id, JobAction.START, idempotency_key="start-1")

    with (
        pytest.raises(IntegrityError, match="uq_workflow_jobs_one_active_per_run"),
        session_factory() as session,
        session.begin(),
    ):
        enqueue_job(session, ids.run_id, JobAction.RESUME, idempotency_key="resume-1")
