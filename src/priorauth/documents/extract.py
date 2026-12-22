"""Canonical text extraction into segments with stable locations (FR-04). No OCR.

- PDF: one segment per page with text (`page.get_text("text", sort=True)`).
- TXT: one segment per blank-line-separated section.

Every segment's text is canonicalized with the same function the citation validator uses.
`doc_char_start/end` index into the document text, defined as the segments' texts joined by a
single space, so a span can be located in a segment or in the whole document interchangeably.
"""

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

import pymupdf

from priorauth.domain.canonical import canonicalize
from priorauth.domain.enums import DocumentErrorCode, ProcessingStatus

EXTRACTION_VERSION = "v1"

_SECTION_BREAK = re.compile(r"\n[ \t]*\n")

# Instruction-like text inside a document is untrusted data; flag it for the reviewer (§5.6).
_INSTRUCTION_LIKE = re.compile(
    r"ignore (all |any )?(previous|prior|above) instructions"
    r"|disregard (all |any |the )?(previous |prior |above )?instructions"
    r"|you are now (the|an?) "
    r"|system prompt"
    r"|act as (the|an?) (approver|reviewer|assistant)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SegmentDraft:
    ordinal: int
    page_number: int | None
    section_label: str
    canonical_text: str
    doc_char_start: int
    doc_char_end: int
    text_hash: str


@dataclass(frozen=True)
class ExtractionResult:
    status: ProcessingStatus
    segments: list[SegmentDraft] = field(default_factory=list)
    page_count: int | None = None
    error_code: DocumentErrorCode | None = None
    error_detail: str | None = None
    warnings: list[dict[str, Any]] = field(default_factory=list)


def detect_instruction_like_text(text: str) -> bool:
    return _INSTRUCTION_LIKE.search(text) is not None


def _failed(
    code: DocumentErrorCode, detail: str, page_count: int | None = None
) -> ExtractionResult:
    return ExtractionResult(
        status=ProcessingStatus.FAILED, error_code=code, error_detail=detail, page_count=page_count
    )


def _build(
    chunks: list[tuple[int | None, str, str]],
    page_count: int | None,
    warnings: list[dict[str, Any]],
) -> ExtractionResult:
    segments: list[SegmentDraft] = []
    position = 0
    for page_number, label, raw in chunks:
        text = canonicalize(raw)
        if not text:
            continue
        if segments:
            position += 1  # the joining space
        segments.append(
            SegmentDraft(
                ordinal=len(segments),
                page_number=page_number,
                section_label=label,
                canonical_text=text,
                doc_char_start=position,
                doc_char_end=position + len(text),
                text_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
            )
        )
        position += len(text)
    if any(detect_instruction_like_text(s.canonical_text) for s in segments):
        warnings = [
            *warnings,
            {
                "kind": "instruction_like_text",
                "detail": "The document contains text that looks like instructions to an AI "
                "system. It is treated as data and ignored; a reviewer should check it.",
            },
        ]
    return ExtractionResult(
        status=ProcessingStatus.PROCESSED,
        segments=segments,
        page_count=page_count,
        warnings=warnings,
    )


def _extract_txt(data: bytes) -> ExtractionResult:
    text = data.decode("utf-8-sig").replace("\r\n", "\n")
    sections = [s for s in _SECTION_BREAK.split(text) if canonicalize(s)]
    if not sections:
        return _failed(DocumentErrorCode.FILE_EMPTY, "The text file is empty.")
    chunks: list[tuple[int | None, str, str]] = [
        (None, f"section {i}", s) for i, s in enumerate(sections, start=1)
    ]
    return _build(chunks, None, [])


def _extract_pdf(data: bytes, max_pages: int) -> ExtractionResult:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:  # PyMuPDF raises several types for damaged files
        return _failed(
            DocumentErrorCode.FILE_CORRUPT,
            "The PDF could not be opened; it may be damaged or truncated. Re-export it.",
        )
    with doc:
        if doc.needs_pass:
            return _failed(
                DocumentErrorCode.FILE_ENCRYPTED,
                "The PDF is password-protected. Upload an unprotected copy.",
            )
        page_count = doc.page_count
        if page_count == 0:
            return _failed(DocumentErrorCode.FILE_EMPTY, "The PDF has no pages.", 0)
        if page_count > max_pages:
            return _failed(
                DocumentErrorCode.LIMIT_EXCEEDED,
                f"The PDF has {page_count} pages; the limit is {max_pages}. Split the file.",
                page_count,
            )
        chunks: list[tuple[int | None, str, str]] = []
        image_only_pages: list[int] = []
        try:
            for number, page in enumerate(doc, start=1):
                text = page.get_text("text", sort=True)
                if canonicalize(text):
                    chunks.append((number, f"page {number}", text))
                elif page.get_images():
                    image_only_pages.append(number)
        except Exception:
            return _failed(
                DocumentErrorCode.FILE_CORRUPT,
                "Text could not be read from the PDF; it may be damaged. Re-export it.",
                page_count,
            )

    if not chunks:
        if image_only_pages:
            return _failed(
                DocumentErrorCode.FILE_IMAGE_ONLY,
                "The PDF contains only images (for example a scan) and no text. OCR is not "
                "supported; upload a text-based PDF or a transcription.",
                page_count,
            )
        return _failed(DocumentErrorCode.FILE_EMPTY, "The PDF contains no text.", page_count)

    warnings: list[dict[str, Any]] = [
        {"kind": "image_only_page", "page": n, "detail": f"Page {n} has images but no text."}
        for n in image_only_pages
    ]
    return _build(chunks, page_count, warnings)


def extract_document(data: bytes, media_type: str, *, max_pages: int = 50) -> ExtractionResult:
    if media_type == "application/pdf":
        return _extract_pdf(data, max_pages)
    if media_type == "text/plain":
        return _extract_txt(data)
    return _failed(DocumentErrorCode.FILE_UNSUPPORTED, f"Unsupported media type {media_type}.")
