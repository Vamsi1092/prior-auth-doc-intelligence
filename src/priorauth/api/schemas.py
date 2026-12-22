"""Request and response models for the HTTP API."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from priorauth.domain.enums import (
    CaseLaterality,
    DocumentErrorCode,
    NodeType,
    Pathway,
    PolicyMode,
    PolicyReviewStatus,
    Procedure,
    ProcessingStatus,
    ScopeStatus,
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


class CaseList(BaseModel):
    items: list[CaseOut]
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
