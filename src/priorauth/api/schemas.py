"""Request and response models for the HTTP API."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from priorauth.domain.enums import (
    CaseLaterality,
    DocumentErrorCode,
    EvidenceRelationship,
    ExecutionMode,
    FactType,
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
    ValidationStatus,
)


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------- policies


class PolicyVersionSummary(_Out):
    id: uuid.UUID
    payer: str
    policy_number: str
    version: int
    title: str
    mode: PolicyMode
    review_status: PolicyReviewStatus
    config_hash: str
    effective_date: date | None


class RequirementNode(BaseModel):
    id: uuid.UUID
    key: str
    node_type: NodeType
    description: str
    rule_config: dict[str, Any]
    source_locator: dict[str, Any]
    clarification_question: str | None
    children: list["RequirementNode"] = Field(default_factory=list)


class PolicyVersionDetail(PolicyVersionSummary):
    source_url: str | None
    retrieved_at: date | None
    source_hash: str
    scope: dict[str, Any]
    reviewer_ref: str | None
    reviewed_at: datetime | None
    requirements: RequirementNode


class PolicyReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["confirm", "reject"]
    reviewer_ref: str = Field(min_length=1, max_length=200)


# ---------------------------------------------------------------- cases


class CaseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    synthetic_patient_ref: str = Field(pattern=r"^SYN-[A-Z0-9-]{3,32}$")
    procedure: Procedure
    laterality: CaseLaterality
    request_date: date
    selected_pathway: Pathway
    policy_version_id: uuid.UUID


class CaseOut(_Out):
    id: uuid.UUID
    synthetic_patient_ref: str
    procedure: Procedure
    laterality: CaseLaterality
    request_date: date
    selected_pathway: Pathway
    scope_status: ScopeStatus
    policy_version_id: uuid.UUID
    created_at: datetime


class DocumentCounts(BaseModel):
    total: int
    processed: int
    failed: int


class CaseDetail(CaseOut):
    policy_version: PolicyVersionSummary
    document_counts: DocumentCounts


class LatestRunOut(_Out):
    id: uuid.UUID
    status: RunStatus
    review_status: RunReviewStatus
    created_at: datetime


class CaseListItem(CaseOut):
    document_counts: DocumentCounts
    latest_run: LatestRunOut | None


class CaseList(BaseModel):
    items: list[CaseListItem]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------- documents


class DocumentOut(_Out):
    id: uuid.UUID
    case_id: uuid.UUID
    original_filename: str
    sha256: str
    media_type: str
    size_bytes: int
    page_count: int | None
    processing_status: ProcessingStatus
    error_code: DocumentErrorCode | None
    error_detail: str | None
    extraction_version: str
    warnings: list[dict[str, Any]]
    created_at: datetime


class UploadOutcomeOut(_Out):
    filename: str
    outcome: Literal["accepted", "duplicate", "rejected"]
    document_id: uuid.UUID | None
    processing_status: ProcessingStatus | None
    error_code: DocumentErrorCode | None
    message: str | None
    segment_count: int


class UploadResponse(BaseModel):
    outcomes: list[UploadOutcomeOut]


class SegmentOut(BaseModel):
    id: uuid.UUID
    ordinal: int
    page_number: int | None
    section_label: str | None
    text: str
    doc_char_start: int
    doc_char_end: int
    text_hash: str


class SegmentList(BaseModel):
    document: DocumentOut
    segments: list[SegmentOut]


# ---------------------------------------------------------------- runs (M4)


class RunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str | None = Field(default=None, min_length=1, max_length=100)


class RunCreated(BaseModel):
    run_id: uuid.UUID
    job_id: uuid.UUID
    status: RunStatus
    created: bool


class RunSummary(_Out):
    id: uuid.UUID
    case_id: uuid.UUID
    status: RunStatus
    review_status: RunReviewStatus
    stage: RunStage | None
    execution_mode: ExecutionMode
    error_code: RunErrorCode | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class RunEventOut(_Out):
    id: int
    stage: str | None
    event_type: RunEventType
    detail: dict[str, Any]
    created_at: datetime


class ManifestDocumentOut(BaseModel):
    document_id: uuid.UUID
    filename: str
    sha256: str
    processing_status: ProcessingStatus
    error_code: str | None
    ordinal: int


class FactOut(_Out):
    id: uuid.UUID
    ref: str | None
    fact_type: FactType
    validation_status: ValidationStatus
    quote: str
    quote_match: QuoteMatch | None
    document_id: uuid.UUID | None
    segment_id: uuid.UUID | None
    char_start: int | None
    char_end: int | None
    ambiguity: list[Any]
    validation_detail: str | None


class EvidenceOut(BaseModel):
    fact_id: uuid.UUID
    ref: str | None
    relationship: EvidenceRelationship
    quote: str
    document_id: uuid.UUID | None
    filename: str | None
    segment_id: uuid.UUID | None
    page_number: int | None
    char_start: int | None
    char_end: int | None


class FindingOut(BaseModel):
    id: uuid.UUID
    requirement_key: str
    status: Status
    explanation: str
    clarification_question: str | None
    calculation_details: dict[str, Any]
    evidence: list[EvidenceOut]


class RunDetail(RunSummary):
    policy_version_id: uuid.UUID
    pipeline_version: str
    config_hash: str
    model_id: str | None
    prompt_version: str | None
    usage: dict[str, Any]
    completeness: dict[str, Any]
    error_detail: str | None
    stages: list[RunEventOut] = Field(default_factory=list)
    manifest: list[ManifestDocumentOut] = Field(default_factory=list)
    facts: list[FactOut] = Field(default_factory=list)
    findings: list[FindingOut] = Field(default_factory=list)


# ---------------------------------------------------------------- review and reports (M6)


class ReviewCreate(BaseModel):
    reviewer_ref: str = Field(min_length=1, max_length=100)
    action: ReviewAction
    new_status: Status | None = None
    reason: str | None = Field(default=None, max_length=2000)
    event_key: str = Field(
        min_length=1, max_length=100, description="Client-generated; reuse it to retry safely."
    )


class ReviewActionOut(_Out):
    id: uuid.UUID
    seq: int
    run_id: uuid.UUID
    finding_id: uuid.UUID
    reviewer_ref: str
    action: ReviewAction
    new_status: Status | None
    reason: str | None
    event_key: str
    created_at: datetime


class EffectiveFindingOut(BaseModel):
    finding_id: uuid.UUID
    requirement_key: str
    original_status: Status
    effective_status: Status
    review_marker: str
    latest_action_seq: int | None
    open_follow_up: bool
    open_item: bool


class RunReviewOut(BaseModel):
    run_id: uuid.UUID
    run_status: RunStatus
    review_status: RunReviewStatus
    cutoff_seq: int
    actions: list[ReviewActionOut]
    findings: list[EffectiveFindingOut]
    open_items: list[str] = Field(description="Requirement keys of the open items.")


class ResumeCreate(BaseModel):
    intent: Literal["finalize", "cancel"]
    idempotency_key: str = Field(min_length=1, max_length=100)
    requested_by: str | None = Field(default=None, max_length=100)


class ResumeAccepted(BaseModel):
    run_id: uuid.UUID
    job_id: uuid.UUID
    intent: str
    cutoff_seq: int
    created: bool


class ReportSnapshotOut(_Out):
    id: uuid.UUID
    run_id: uuid.UUID
    kind: ReportKind
    format: ReportFormat
    review_cutoff_seq: int
    content_hash: str
    storage_key: str
    pipeline_version: str
    created_at: datetime


# ---------------------------------------------------------------- run list and stats


class RunListItem(RunSummary):
    synthetic_patient_ref: str
    model_id: str | None


class RunList(BaseModel):
    items: list[RunListItem]
    total: int
    limit: int
    offset: int


class StatsOut(BaseModel):
    """Exact dashboard counts. Every enum value is present (zero-filled)."""

    cases_total: int
    runs_total: int
    runs_by_status: dict[RunStatus, int]
    latest_run_by_status: dict[RunStatus, int] = Field(
        description="Each case's most recent run, counted by status."
    )
    latest_run_by_review_status: dict[RunReviewStatus, int]
    cases_without_runs: int
    open_review_count: int = Field(description="Runs currently awaiting a reviewer.")
