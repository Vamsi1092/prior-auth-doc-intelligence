"""Document upload (FR-03) and segments (FR-04).

Each file gets its own outcome and its own transaction, so one bad file never blocks the
others:

- rejected:  wrong type, disguised content, too large, or over the per-case file limit.
             Nothing is stored.
- duplicate: the same bytes (SHA-256) already exist in this case. Nothing new is stored.
- accepted:  stored under a generated key, extracted, and recorded as `processed` or
             `failed` (encrypted, corrupt, image-only, empty, too many pages). Failed
             documents stay visible so runs can disclose them (FR-12, FR-19).
"""

import hashlib
import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from priorauth.config import Settings
from priorauth.db.models import Document, DocumentSegment
from priorauth.documents.extract import EXTRACTION_VERSION, extract_document
from priorauth.documents.intake import IntakeRejected, check_file, display_name
from priorauth.domain.enums import DocumentErrorCode, ProcessingStatus
from priorauth.errors import AppError, ErrorCode
from priorauth.services.cases import get_case
from priorauth.storage import LocalStorage

_SEGMENT_NAMESPACE = uuid.UUID("5b0f5c6e-6c1e-4d0a-9f55-0d3c2f0a7e11")


@dataclass(frozen=True)
class UploadOutcome:
    filename: str
    outcome: Literal["accepted", "duplicate", "rejected"]
    document_id: uuid.UUID | None = None
    processing_status: ProcessingStatus | None = None
    error_code: DocumentErrorCode | None = None
    message: str | None = None
    segment_count: int = 0


def segment_id(document_id: uuid.UUID, extraction_version: str, ordinal: int) -> uuid.UUID:
    """Deterministic, so re-extraction with the same version yields the same IDs."""
    return uuid.uuid5(_SEGMENT_NAMESPACE, f"{document_id}:{extraction_version}:{ordinal}")


def _existing_document(session: Session, case_id: uuid.UUID, sha256: str) -> Document | None:
    return session.scalars(
        select(Document).where(Document.case_id == case_id, Document.sha256 == sha256)
    ).one_or_none()


def upload_documents(
    session: Session,
    storage: LocalStorage,
    settings: Settings,
    case_id: uuid.UUID,
    files: list[tuple[str, bytes]],
) -> list[UploadOutcome]:
    get_case(session, case_id)
    session.rollback()  # end the read transaction; each file commits on its own
    max_bytes = settings.max_file_mb * 1024 * 1024
    return [
        _upload_one(session, storage, settings, case_id, raw_name, data, max_bytes)
        for raw_name, data in files
    ]


def _upload_one(
    session: Session,
    storage: LocalStorage,
    settings: Settings,
    case_id: uuid.UUID,
    raw_name: str,
    data: bytes,
    max_bytes: int,
) -> UploadOutcome:
    name = display_name(raw_name)
    count = session.scalar(select(func.count()).where(Document.case_id == case_id)) or 0
    if count >= settings.max_files_per_case:
        session.rollback()
        return UploadOutcome(
            name,
            "rejected",
            error_code=DocumentErrorCode.LIMIT_EXCEEDED,
            message=f"A case can hold at most {settings.max_files_per_case} files.",
        )
    try:
        media_type = check_file(name, data, max_bytes=max_bytes)
    except IntakeRejected as rejected:
        session.rollback()
        return UploadOutcome(name, "rejected", error_code=rejected.code, message=rejected.message)

    sha256 = hashlib.sha256(data).hexdigest()
    existing = _existing_document(session, case_id, sha256)
    if existing is not None:
        session.rollback()
        return _duplicate(name, existing)

    document_id = uuid.uuid4()
    extension = ".pdf" if media_type == "application/pdf" else ".txt"
    storage_key = f"cases/{case_id}/{document_id}{extension}"
    storage.put(storage_key, data)

    result = extract_document(data, media_type, max_pages=settings.max_pdf_pages_per_run)
    document = Document(
        id=document_id,
        case_id=case_id,
        original_filename=name,
        storage_key=storage_key,
        sha256=sha256,
        media_type=media_type,
        size_bytes=len(data),
        page_count=result.page_count,
        processing_status=result.status,
        error_code=result.error_code,
        error_detail=result.error_detail,
        extraction_version=EXTRACTION_VERSION,
        warnings=result.warnings,
    )
    session.add(document)
    session.flush()
    for draft in result.segments:
        session.add(
            DocumentSegment(
                id=segment_id(document_id, EXTRACTION_VERSION, draft.ordinal),
                document_id=document_id,
                extraction_version=EXTRACTION_VERSION,
                ordinal=draft.ordinal,
                page_number=draft.page_number,
                section_label=draft.section_label,
                canonical_text=draft.canonical_text,
                doc_char_start=draft.doc_char_start,
                doc_char_end=draft.doc_char_end,
                text_hash=draft.text_hash,
            )
        )
    try:
        session.commit()
    except IntegrityError:
        session.rollback()  # a concurrent upload of the same bytes won the race
        existing = _existing_document(session, case_id, sha256)
        session.rollback()
        if existing is None:
            raise
        return _duplicate(name, existing)

    message = (
        result.error_detail
        if result.status is ProcessingStatus.FAILED
        else f"Processed into {len(result.segments)} segments."
    )
    return UploadOutcome(
        name,
        "accepted",
        document_id=document_id,
        processing_status=result.status,
        error_code=result.error_code,
        message=message,
        segment_count=len(result.segments),
    )


def _duplicate(name: str, existing: Document) -> UploadOutcome:
    return UploadOutcome(
        name,
        "duplicate",
        document_id=existing.id,
        processing_status=existing.processing_status,
        error_code=existing.error_code,
        message=f"Identical to '{existing.original_filename}', already in this case.",
    )


def list_documents(session: Session, case_id: uuid.UUID) -> list[Document]:
    get_case(session, case_id)
    stmt = select(Document).where(Document.case_id == case_id).order_by(Document.created_at)
    return list(session.scalars(stmt))


def get_document(session: Session, document_id: uuid.UUID) -> Document:
    document = session.get(Document, document_id)
    if document is None:
        raise AppError(ErrorCode.NOT_FOUND, "Document not found.")
    return document


def get_segments(session: Session, document_id: uuid.UUID) -> list[DocumentSegment]:
    document = get_document(session, document_id)
    stmt = (
        select(DocumentSegment)
        .where(
            DocumentSegment.document_id == document_id,
            DocumentSegment.extraction_version == document.extraction_version,
        )
        .order_by(DocumentSegment.ordinal)
    )
    return list(session.scalars(stmt))
