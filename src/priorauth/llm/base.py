"""The extraction interface (plan D1, §5.5). Every extractor, demo or LLM, implements it.

An extractor only reads: it receives readable documents as segments, each with a short
marker, and returns `FactLLM`s that cite a marker and a verbatim quote. It never sees policy
rules and never judges requirements. Python validates every citation afterwards.
"""

import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from priorauth.domain.enums import RunErrorCode
from priorauth.domain.facts import FactLLM


def segment_marker(segment_id: uuid.UUID | str) -> str:
    """The short, stable marker a segment carries in extractor input, e.g. `S-7f3a91bc`."""
    return "S-" + uuid.UUID(str(segment_id)).hex[:8]


@dataclass(frozen=True)
class SegmentInput:
    marker: str
    text: str  # canonical text
    page_number: int | None
    doc_char_start: int  # offsets into the document's canonical text
    doc_char_end: int


@dataclass(frozen=True)
class DocumentInput:
    document_id: str
    sha256: str
    filename: str
    segments: tuple[SegmentInput, ...]


@dataclass(frozen=True)
class FeedbackItem:
    """A fact from the previous attempt that failed validation (for the one re-extraction)."""

    segment_ref: str
    quote: str
    problem: str  # a ValidationStatus value


@dataclass(frozen=True)
class ExtractionRequest:
    documents: tuple[DocumentInput, ...]
    attempt: int = 0  # 0 first pass, 1 re-extraction with feedback
    feedback: tuple[FeedbackItem, ...] = ()


@dataclass(frozen=True)
class ExtractionResult:
    facts: tuple[FactLLM, ...]
    call_key: str  # identifies this call; with item_index it makes fact inserts idempotent
    model_id: str
    prompt_version: str | None
    usage: dict[str, Any] = field(default_factory=dict)  # tokens; never document text
    cache_hit: bool = False
    duration_ms: int = 0


class ExtractionError(Exception):
    """A deterministic extraction failure with a stable run error code."""

    def __init__(self, code: RunErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class FactExtractor(Protocol):
    def extract(self, request: ExtractionRequest) -> ExtractionResult: ...
