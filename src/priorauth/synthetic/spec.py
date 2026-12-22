"""Packet spec schema (plan §8.1, §8.2).

One YAML file per case holds the case metadata, the documents (with evidence markers in their
bodies), fact-level labels and the expected outcome. Evidence is marked inline:

    Pt reports [[E1|ongoing L knee pain]] x3 months.

The generator strips the markers, so the rendered document reads naturally, and records where
each marked span is. Labels are written by a person, never by the model under evaluation.
"""

import re
from dataclasses import dataclass
from datetime import date
from datetime import date as Date  # noqa: N812 - DocumentSpec has a field named `date`
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from priorauth.domain.enums import Laterality, Pathway, Status
from priorauth.domain.facts import FactLLM

_MARKER = re.compile(r"\[\[([A-Za-z][A-Za-z0-9_]*)\|(.+?)\]\]", re.DOTALL)
_UNRESOLVED = "<resolved by the generator>"


@dataclass(frozen=True)
class Marker:
    marker_id: str
    text: str
    start: int  # offsets in the marker-free body text
    end: int


def parse_markers(body: str) -> tuple[str, dict[str, Marker]]:
    """Return the body without markers, and each marker's span in that clean text."""
    out: list[str] = []
    markers: dict[str, Marker] = {}
    position = 0  # in `body`
    length = 0  # of the clean text built so far
    for match in _MARKER.finditer(body):
        before = body[position : match.start()]
        out.append(before)
        length += len(before)
        marker_id, text = match.group(1), match.group(2)
        if marker_id in markers:
            raise ValueError(f"duplicate marker '{marker_id}'")
        markers[marker_id] = Marker(marker_id, text, length, length + len(text))
        out.append(text)
        length += len(text)
        position = match.end()
    out.append(body[position:])
    clean = "".join(out)
    if "[[" in clean or "]]" in clean:
        raise ValueError("malformed marker: expected [[ID|text]]")
    return clean, markers


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class CaseMeta(_Strict):
    case_key: str = Field(pattern=r"^case_\d{3}$")
    patient_ref: str = Field(pattern=r"^SYN-\d{4}$")
    title: str = Field(min_length=1)
    scenario: str = Field(min_length=1)
    pathway: Pathway | None
    laterality: Laterality
    request_date: date
    split: Literal["dev", "heldout"]
    # Base-note family (plan §8.1): variants sharing text must stay in one split. Optional so
    # the first five specs stay unchanged; a case without a group is its own family.
    group: str | None = Field(default=None, pattern=r"^[a-z0-9_]+$")

    @property
    def effective_group(self) -> str:
        return self.group or self.case_key


DocFormat = Literal["txt", "pdf", "pdf_image_only", "pdf_encrypted", "pdf_corrupt"]
# Formats whose text cannot be read, so they cannot carry evidence markers.
UNREADABLE_FORMATS: frozenset[str] = frozenset({"pdf_image_only", "pdf_encrypted", "pdf_corrupt"})


class DocumentSpec(_Strict):
    file: str = Field(pattern=r"^\d{2}_[a-z0-9_]+\.(txt|pdf)$")
    format: DocFormat
    doc_type: Literal[
        "clinic_note", "therapy_note", "imaging_report", "order", "referral", "letter"
    ]
    title: str = Field(min_length=1)
    date: Date | None = None
    body: str = Field(min_length=1)

    @model_validator(mode="after")
    def _extension_matches_format(self) -> Self:
        wanted = ".txt" if self.format == "txt" else ".pdf"
        if not self.file.endswith(wanted):
            raise ValueError(f"file extension of '{self.file}' does not match format {self.format}")
        return self


class LabelFact(FactLLM):
    """A fact label. The quote comes from the marker; the segment is resolved in M3/M4."""

    marker: str
    segment_id: str = _UNRESOLVED
    quote: str = _UNRESOLVED

    @model_validator(mode="after")
    def _quote_and_segment_come_from_the_marker(self) -> Self:
        if self.quote != _UNRESOLVED or self.segment_id != _UNRESOLVED:
            raise ValueError("labels must not set quote or segment_id; mark the text instead")
        return self


class ExpectedDocument(_Strict):
    outcome: Literal["processed", "failed"]
    error_code: (
        Literal["FILE_UNSUPPORTED", "FILE_ENCRYPTED", "FILE_CORRUPT", "FILE_IMAGE_ONLY"] | None
    ) = None


class ExpectedFinding(_Strict):
    status: Status
    why: str = Field(min_length=1)  # the hand explanation (PRD exit test)


class ExpectedWarning(_Strict):
    file: str
    kind: Literal["instruction_like_text"]


class Expected(_Strict):
    documents: dict[str, ExpectedDocument]
    findings: dict[str, ExpectedFinding]
    warnings: tuple[ExpectedWarning, ...] = ()


class CaseSpec(_Strict):
    case: CaseMeta
    documents: tuple[DocumentSpec, ...] = Field(min_length=1)
    facts: tuple[LabelFact, ...] = ()
    expected: Expected

    @model_validator(mode="after")
    def _cross_checks(self) -> Self:
        problems: list[str] = []
        files = [d.file for d in self.documents]
        if len(set(files)) != len(files):
            problems.append("duplicate document file names")

        marker_ids: set[str] = set()
        for doc in self.documents:
            _, markers = parse_markers(doc.body)
            if doc.format in UNREADABLE_FORMATS and markers:
                problems.append(f"'{doc.file}' is unreadable, so it cannot carry evidence markers")
            for marker_id in markers:
                if marker_id in marker_ids:
                    problems.append(f"marker '{marker_id}' is used in more than one document")
                marker_ids.add(marker_id)

        labelled = [f.marker for f in self.facts]
        for marker_id in labelled:
            if marker_id not in marker_ids:
                problems.append(f"fact label references unknown marker '{marker_id}'")
        for marker_id in sorted(marker_ids - set(labelled)):
            problems.append(f"marker '{marker_id}' has no fact label")
        if len(set(labelled)) != len(labelled):
            problems.append("a marker is labelled more than once")

        for name in sorted(set(files) - set(self.expected.documents)):
            problems.append(f"no expected processing outcome for '{name}'")
        for name in sorted(set(self.expected.documents) - set(files)):
            problems.append(f"expected outcome for unknown document '{name}'")
        for warning in self.expected.warnings:
            if warning.file not in files:
                problems.append(f"warning for unknown document '{warning.file}'")

        if problems:
            raise ValueError("; ".join(problems))
        return self
