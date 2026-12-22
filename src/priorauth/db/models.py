"""ORM models (plan §4). Revision 0001: policies, cases, documents and segments.
Revision 0002 (M4): runs, run manifest, facts, findings, evidence, jobs and events.
Revision 0003 (M6): append-only review actions and immutable report snapshots.

Conventions (§4.1): UUID keys generated in Python, timestamptz in UTC, enums stored as text
with CHECK constraints, JSONB only for flexible payloads, an index on every foreign key, and
composite foreign keys that make cross-case links impossible (§4.4). Immutability triggers
live in the migrations (§4.5).
"""

import uuid
from datetime import date, datetime
from enum import Enum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from priorauth.domain.enums import (
    ACTIVE_JOB_STATUSES,
    ACTIVE_RUN_STATUSES,
    CaseLaterality,
    DocumentErrorCode,
    EvidenceRelationship,
    ExecutionMode,
    FactType,
    JobAction,
    JobStatus,
    Laterality,
    NodeType,
    Pathway,
    PolicyMode,
    PolicyReviewStatus,
    Procedure,
    ProcessingStatus,
    QuoteMatch,
    ReportFormat,
    ReportKind,
    ReviewAction,
    RunErrorCode,
    RunEventType,
    RunReviewStatus,
    RunStage,
    RunStatus,
    ScopeStatus,
    Status,
    TemporalState,
    ValidationStatus,
)

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def text_enum(enum_cls: type[Enum], name: str) -> SAEnum:
    """A Python enum stored as text with a CHECK constraint (not a native Postgres enum)."""
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=40,
        values_callable=lambda members: [m.value for m in members],
        validate_strings=True,
    )


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


JsonDict = dict[str, Any]


class PolicyVersion(Base):
    __tablename__ = "policy_versions"

    id: Mapped[uuid.UUID] = _pk()
    payer: Mapped[str] = mapped_column(String(200))
    policy_number: Mapped[str] = mapped_column(String(100))
    version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    mode: Mapped[PolicyMode] = mapped_column(text_enum(PolicyMode, "mode"))
    source_url: Mapped[str | None] = mapped_column(Text)
    retrieved_at: Mapped[date | None] = mapped_column(Date)
    effective_date: Mapped[date | None] = mapped_column(Date)
    snapshot_storage_key: Mapped[str | None] = mapped_column(Text)
    source_hash: Mapped[str] = mapped_column(String(64))
    config_hash: Mapped[str] = mapped_column(String(64))
    config: Mapped[JsonDict] = mapped_column(JSONB)  # the validated policy document
    scope: Mapped[JsonDict] = mapped_column(JSONB)
    review_status: Mapped[PolicyReviewStatus] = mapped_column(
        text_enum(PolicyReviewStatus, "review_status")
    )
    reviewer_ref: Mapped[str | None] = mapped_column(String(200))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint("payer", "policy_number", "config_hash"),
        CheckConstraint(
            "review_status <> 'confirmed' "
            "OR (reviewer_ref IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="confirmed_has_reviewer",
        ),
    )


class PolicyRequirement(Base):
    __tablename__ = "policy_requirements"

    id: Mapped[uuid.UUID] = _pk()
    policy_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("policy_versions.id"), index=True
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    key: Mapped[str] = mapped_column(String(64))
    node_type: Mapped[NodeType] = mapped_column(text_enum(NodeType, "node_type"))
    description: Mapped[str] = mapped_column(Text)
    rule_config: Mapped[JsonDict] = mapped_column(JSONB)
    source_locator: Mapped[JsonDict] = mapped_column(JSONB)
    clarification_question: Mapped[str | None] = mapped_column(Text)
    ordinal: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint("policy_version_id", "key"),
        UniqueConstraint("id", "policy_version_id"),
        # A parent must belong to the same policy version.
        ForeignKeyConstraint(
            ["parent_id", "policy_version_id"],
            ["policy_requirements.id", "policy_requirements.policy_version_id"],
            name="fk_policy_requirements_parent_same_version",
        ),
    )


class Case(Base):
    __tablename__ = "cases"

    id: Mapped[uuid.UUID] = _pk()
    synthetic_patient_ref: Mapped[str] = mapped_column(String(40), index=True)
    procedure: Mapped[Procedure] = mapped_column(text_enum(Procedure, "procedure"))
    laterality: Mapped[CaseLaterality] = mapped_column(text_enum(CaseLaterality, "laterality"))
    request_date: Mapped[date] = mapped_column(Date)
    policy_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("policy_versions.id"), index=True
    )
    selected_pathway: Mapped[Pathway] = mapped_column(text_enum(Pathway, "selected_pathway"))
    scope_status: Mapped[ScopeStatus] = mapped_column(text_enum(ScopeStatus, "scope_status"))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "synthetic_patient_ref ~ '^SYN-[A-Z0-9-]{3,32}$'", name="synthetic_patient_ref"
        ),
    )


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = _pk()
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    original_filename: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(Text, unique=True)
    sha256: Mapped[str] = mapped_column(String(64))
    media_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    page_count: Mapped[int | None] = mapped_column(Integer)
    document_date: Mapped[date | None] = mapped_column(Date)
    processing_status: Mapped[ProcessingStatus] = mapped_column(
        text_enum(ProcessingStatus, "processing_status")
    )
    error_code: Mapped[DocumentErrorCode | None] = mapped_column(
        text_enum(DocumentErrorCode, "error_code")
    )
    error_detail: Mapped[str | None] = mapped_column(Text)
    extraction_version: Mapped[str] = mapped_column(String(40))
    warnings: Mapped[list[JsonDict]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint("case_id", "sha256"),
        UniqueConstraint("id", "case_id"),
        CheckConstraint(
            "(processing_status = 'failed') = (error_code IS NOT NULL)",
            name="failed_has_error_code",
        ),
    )


class DocumentSegment(Base):
    __tablename__ = "document_segments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)  # deterministic (uuid5)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"), index=True)
    extraction_version: Mapped[str] = mapped_column(String(40))
    ordinal: Mapped[int] = mapped_column(Integer)
    page_number: Mapped[int | None] = mapped_column(Integer)
    section_label: Mapped[str | None] = mapped_column(String(100))
    canonical_text: Mapped[str] = mapped_column(Text)
    doc_char_start: Mapped[int] = mapped_column(Integer)
    doc_char_end: Mapped[int] = mapped_column(Integer)
    text_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint("document_id", "extraction_version", "ordinal"),
        UniqueConstraint("id", "document_id"),
        CheckConstraint("doc_char_end >= doc_char_start", name="offsets_ordered"),
    )


# ---------------------------------------------------------------- runs (revision 0002, M4)

_EMPTY_OBJECT = text("'{}'::jsonb")
_EMPTY_ARRAY = text("'[]'::jsonb")


def _updated_at() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


def _status_in(values: tuple[Enum, ...]) -> str:
    return "status IN (" + ", ".join(f"'{v.value}'" for v in values) + ")"


_ACTIVE_RUN = _status_in(ACTIVE_RUN_STATUSES)
_ACTIVE_JOB = _status_in(ACTIVE_JOB_STATUSES)


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id: Mapped[uuid.UUID] = _pk()
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"))
    policy_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("policy_versions.id"), index=True
    )
    selected_pathway: Mapped[Pathway] = mapped_column(text_enum(Pathway, "selected_pathway"))
    case_snapshot: Mapped[JsonDict] = mapped_column(JSONB)
    thread_id: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[RunStatus] = mapped_column(text_enum(RunStatus, "status"))
    review_status: Mapped[RunReviewStatus] = mapped_column(
        text_enum(RunReviewStatus, "review_status")
    )
    stage: Mapped[RunStage | None] = mapped_column(text_enum(RunStage, "stage"))
    execution_mode: Mapped[ExecutionMode] = mapped_column(
        text_enum(ExecutionMode, "execution_mode")
    )
    model_id: Mapped[str | None] = mapped_column(String(100))
    prompt_version: Mapped[str | None] = mapped_column(String(40))
    pipeline_version: Mapped[str] = mapped_column(String(40))
    config_hash: Mapped[str] = mapped_column(String(64))
    usage: Mapped[JsonDict] = mapped_column(JSONB, default=dict, server_default=_EMPTY_OBJECT)
    completeness: Mapped[JsonDict] = mapped_column(
        JSONB, default=dict, server_default=_EMPTY_OBJECT
    )
    error_code: Mapped[RunErrorCode | None] = mapped_column(text_enum(RunErrorCode, "error_code"))
    error_detail: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()

    __table_args__ = (
        UniqueConstraint("id", "case_id"),
        UniqueConstraint("id", "policy_version_id"),
        CheckConstraint(
            "status <> 'failed' OR error_code IS NOT NULL", name="failed_has_error_code"
        ),
        # At most one active run per case (FR-14 duplicate-execution guard).
        Index(
            "uq_analysis_runs_one_active_per_case",
            "case_id",
            unique=True,
            postgresql_where=text(_ACTIVE_RUN),
        ),
        # Also serves as the index on the case_id foreign key.
        Index("ix_analysis_runs_case_id_created_at", "case_id", text("created_at DESC")),
    )


class RunDocument(Base):
    """The run manifest: which documents (and which bytes/extraction) a run analysed."""

    __tablename__ = "run_documents"

    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, index=True)
    case_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    sha256: Mapped[str] = mapped_column(String(64))
    extraction_version: Mapped[str] = mapped_column(String(40))
    ordinal: Mapped[int] = mapped_column(Integer)
    processing_status: Mapped[ProcessingStatus] = mapped_column(
        text_enum(ProcessingStatus, "processing_status")
    )
    error_code: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        ForeignKeyConstraint(["run_id", "case_id"], ["analysis_runs.id", "analysis_runs.case_id"]),
        ForeignKeyConstraint(["document_id", "case_id"], ["documents.id", "documents.case_id"]),
    )


class ExtractedFact(Base):
    __tablename__ = "extracted_facts"

    id: Mapped[uuid.UUID] = _pk()
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_runs.id"))
    document_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    segment_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    segment_ref: Mapped[str] = mapped_column(String(64))  # the marker the extractor cited
    ref: Mapped[str | None] = mapped_column(String(16))  # display label ("F3") once valid
    fact_type: Mapped[FactType] = mapped_column(text_enum(FactType, "fact_type"))
    value: Mapped[JsonDict] = mapped_column(JSONB)
    event_date: Mapped[date | None] = mapped_column(Date)
    duration_days: Mapped[int | None] = mapped_column(Integer)
    laterality: Mapped[Laterality] = mapped_column(text_enum(Laterality, "laterality"))
    negated: Mapped[bool] = mapped_column(Boolean)
    temporal_state: Mapped[TemporalState] = mapped_column(
        text_enum(TemporalState, "temporal_state")
    )
    quote: Mapped[str] = mapped_column(Text)
    char_start: Mapped[int | None] = mapped_column(Integer)  # segment-relative
    char_end: Mapped[int | None] = mapped_column(Integer)
    quote_match: Mapped[QuoteMatch | None] = mapped_column(text_enum(QuoteMatch, "quote_match"))
    match_count: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    validation_status: Mapped[ValidationStatus] = mapped_column(
        text_enum(ValidationStatus, "validation_status")
    )
    validation_detail: Mapped[str | None] = mapped_column(Text)
    ambiguity: Mapped[list[Any]] = mapped_column(JSONB, default=list, server_default=_EMPTY_ARRAY)
    source_call_key: Mapped[str] = mapped_column(String(64))
    item_index: Mapped[int] = mapped_column(Integer)
    extraction_attempt: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint("run_id", "source_call_key", "item_index"),
        UniqueConstraint("id", "run_id"),
        UniqueConstraint("run_id", "ref"),
        # §4.4 (2): a fact cites only a document in its run's manifest.
        ForeignKeyConstraint(
            ["run_id", "document_id"], ["run_documents.run_id", "run_documents.document_id"]
        ),
        # §4.4 (3): the segment belongs to the cited document.
        ForeignKeyConstraint(
            ["segment_id", "document_id"],
            ["document_segments.id", "document_segments.document_id"],
        ),
        CheckConstraint(
            "validation_status = 'invalid_reference' "
            "OR (document_id IS NOT NULL AND segment_id IS NOT NULL)",
            name="reference_resolved",
        ),
        CheckConstraint(
            "validation_status <> 'valid' OR (char_start IS NOT NULL AND char_end IS NOT NULL "
            "AND quote_match IS NOT NULL AND ref IS NOT NULL)",
            name="valid_is_located",
        ),
        # Also serves as the index on the run_id foreign key.
        Index("ix_extracted_facts_run_id_fact_type", "run_id", "fact_type"),
    )


class FindingRow(Base):
    """A persisted finding (named to avoid clashing with `domain.rules.Finding`)."""

    __tablename__ = "findings"

    id: Mapped[uuid.UUID] = _pk()
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    policy_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    requirement_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    requirement_key: Mapped[str] = mapped_column(String(64))
    status: Mapped[Status] = mapped_column(text_enum(Status, "status"))
    explanation: Mapped[str] = mapped_column(Text)
    clarification_question: Mapped[str | None] = mapped_column(Text)
    calculation_details: Mapped[JsonDict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint("run_id", "requirement_id"),  # also indexes run_id
        UniqueConstraint("id", "run_id"),
        # §4.4 (4): only requirements of the run's own policy version.
        ForeignKeyConstraint(
            ["run_id", "policy_version_id"],
            ["analysis_runs.id", "analysis_runs.policy_version_id"],
        ),
        ForeignKeyConstraint(
            ["requirement_id", "policy_version_id"],
            ["policy_requirements.id", "policy_requirements.policy_version_id"],
            name="fk_findings_requirement_same_version",  # the generated name exceeds 63 chars
        ),
    )


class FindingEvidence(Base):
    __tablename__ = "finding_evidence"

    finding_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    fact_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    relationship: Mapped[EvidenceRelationship] = mapped_column(
        text_enum(EvidenceRelationship, "relationship")
    )
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        # §4.4 (5): both sides carry run_id, so evidence cannot cross runs.
        ForeignKeyConstraint(["finding_id", "run_id"], ["findings.id", "findings.run_id"]),
        ForeignKeyConstraint(
            ["fact_id", "run_id"], ["extracted_facts.id", "extracted_facts.run_id"]
        ),
    )


class WorkflowJob(Base):
    __tablename__ = "workflow_jobs"

    id: Mapped[uuid.UUID] = _pk()
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_runs.id"), index=True)
    action: Mapped[JobAction] = mapped_column(text_enum(JobAction, "action"))
    status: Mapped[JobStatus] = mapped_column(text_enum(JobStatus, "status"))
    payload: Mapped[JsonDict] = mapped_column(JSONB, default=dict, server_default=_EMPTY_OBJECT)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, server_default=text("3"))
    lease_owner: Mapped[str | None] = mapped_column(String(100))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True)
    last_error: Mapped[str | None] = mapped_column(Text)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()

    __table_args__ = (
        Index(
            "uq_workflow_jobs_one_active_per_run",
            "run_id",
            unique=True,
            postgresql_where=text(_ACTIVE_JOB),
        ),
        Index(
            "ix_workflow_jobs_queued_available_at",
            "status",
            "available_at",
            postgresql_where=text("status = 'queued'"),
        ),
    )


class RunEvent(Base):
    __tablename__ = "run_events"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_runs.id"))
    stage: Mapped[str | None] = mapped_column(String(40))
    event_type: Mapped[RunEventType] = mapped_column(text_enum(RunEventType, "event_type"))
    detail: Mapped[JsonDict] = mapped_column(JSONB, default=dict, server_default=_EMPTY_OBJECT)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        # Also serves as the index on the run_id foreign key.
        Index("ix_run_events_run_id_id", "run_id", "id"),
    )


class ReviewActionRow(Base):
    """One reviewer decision (FR-21, FR-22). Append-only: a trigger blocks UPDATE and DELETE.

    `seq` orders all actions; a report records the highest `seq` it includes (its cutoff).
    """

    __tablename__ = "review_actions"

    id: Mapped[uuid.UUID] = _pk()
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    finding_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    reviewer_ref: Mapped[str] = mapped_column(String(100))
    action: Mapped[ReviewAction] = mapped_column(text_enum(ReviewAction, "action"))
    new_status: Mapped[Status | None] = mapped_column(text_enum(Status, "new_status"))
    reason: Mapped[str | None] = mapped_column(Text)
    event_key: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        # §4.4 (6): an action targets a finding of the stated run.
        ForeignKeyConstraint(["finding_id", "run_id"], ["findings.id", "findings.run_id"]),
        CheckConstraint(
            "action <> 'override' OR (new_status IS NOT NULL "
            "AND reason IS NOT NULL AND length(btrim(reason)) > 0)",
            name="override_has_status_and_reason",
        ),
        CheckConstraint(
            "action = 'override' OR new_status IS NULL", name="only_override_sets_status"
        ),
        CheckConstraint("length(btrim(reviewer_ref)) > 0", name="reviewer_ref_not_blank"),
        # Also serves as the index on the run_id side of the foreign key.
        Index("ix_review_actions_run_id_seq", "run_id", "seq"),
    )


class ReportSnapshot(Base):
    """A stored report file (FR-26, FR-27). Immutable; the file lives at a content-hash key."""

    __tablename__ = "report_snapshots"

    id: Mapped[uuid.UUID] = _pk()
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_runs.id"))
    kind: Mapped[ReportKind] = mapped_column(text_enum(ReportKind, "kind"))
    format: Mapped[ReportFormat] = mapped_column(text_enum(ReportFormat, "format"))
    review_cutoff_seq: Mapped[int] = mapped_column(BigInteger)
    content_hash: Mapped[str] = mapped_column(String(64))  # sha256 of the stored bytes
    storage_key: Mapped[str] = mapped_column(String(255))
    pipeline_version: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        # Also serves as the index on the run_id foreign key.
        UniqueConstraint("run_id", "kind", "format", "review_cutoff_seq"),
        CheckConstraint("review_cutoff_seq >= 0", name="cutoff_not_negative"),
    )


__all__ = [
    "AnalysisRun",
    "Base",
    "Case",
    "Document",
    "DocumentSegment",
    "ExtractedFact",
    "FindingEvidence",
    "FindingRow",
    "Index",
    "PolicyRequirement",
    "PolicyVersion",
    "ReportSnapshot",
    "ReviewActionRow",
    "RunDocument",
    "RunEvent",
    "WorkflowJob",
]
