"""ORM models (plan §4). Revision 0001: policies, cases, documents and segments.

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
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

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


__all__ = [
    "Base",
    "Case",
    "Document",
    "DocumentSegment",
    "Index",
    "PolicyRequirement",
    "PolicyVersion",
]
