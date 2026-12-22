"""Demo extractor (plan §5.5, decision D5): labelled fixture facts, no model call.

Demo mode only supports the bundled sample cases. Each document is recognised by its SHA-256
from `fixtures/cases/*/labels.json`; its labelled facts are returned citing the marker of the
segment that contains the labelled span. Any other document makes the call fail with
`DEMO_UNSUPPORTED`. Fixtures cannot be corrected, so a re-extraction returns no facts.
"""

import hashlib
import json
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from priorauth.domain.enums import RunErrorCode
from priorauth.domain.facts import FactLLM
from priorauth.llm.base import (
    DocumentInput,
    ExtractionError,
    ExtractionRequest,
    ExtractionResult,
    SegmentInput,
)

DEMO_MODEL_ID = "demo-fixtures"


@dataclass(frozen=True)
class _LabelFact:
    marker: str
    quote: str
    span: tuple[int, int]
    label: Mapping[str, Any]


def _load_index(fixtures_dir: Path) -> dict[str, tuple[_LabelFact, ...]]:
    index: dict[str, tuple[_LabelFact, ...]] = {}
    for path in sorted(fixtures_dir.glob("*/labels.json")):
        labels = json.loads(path.read_text(encoding="utf-8"))
        by_file: dict[str, list[_LabelFact]] = {d["file"]: [] for d in labels["documents"]}
        for item in labels["facts"]:
            start, end = item["span"]
            by_file[item["file"]].append(
                _LabelFact(
                    marker=item["marker"],
                    quote=item["quote"],
                    span=(int(start), int(end)),
                    label=dict(item["label"]),
                )
            )
        for doc in labels["documents"]:
            index[doc["sha256"]] = tuple(by_file[doc["file"]])
    return index


def _call_key(request: ExtractionRequest) -> str:
    payload = {
        "extractor": "demo",
        "attempt": request.attempt,
        "documents": [d.sha256 for d in request.documents],
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _segment_for(document: DocumentInput, fact: _LabelFact) -> SegmentInput:
    start, end = fact.span
    for segment in document.segments:
        if segment.doc_char_start <= start and end <= segment.doc_char_end:
            return segment
    for segment in document.segments:
        if fact.quote in segment.text:
            return segment
    raise ExtractionError(
        RunErrorCode.EXTRACTION_INVALID,
        f"Demo fixture fact {fact.marker} could not be located in any segment of document "
        f"{document.document_id}; fixtures and text extraction have drifted.",
    )


class DemoExtractor:
    """`FactExtractor` that replays the labelled facts of the bundled sample cases."""

    def __init__(self, fixtures_dir: Path) -> None:
        self._index = _load_index(fixtures_dir)

    def extract(self, request: ExtractionRequest) -> ExtractionResult:
        started = time.perf_counter()
        facts: list[FactLLM] = []
        if request.attempt <= 0:  # a re-extraction gets no facts: fixtures cannot be corrected
            unsupported = [d for d in request.documents if d.sha256 not in self._index]
            if unsupported:
                raise ExtractionError(
                    RunErrorCode.DEMO_UNSUPPORTED,
                    f"{len(unsupported)} of {len(request.documents)} documents are not bundled "
                    "sample documents; demo mode supports only the sample cases.",
                )
            for document in request.documents:
                for fact in self._index[document.sha256]:
                    segment = _segment_for(document, fact)
                    facts.append(FactLLM(**fact.label, segment_id=segment.marker, quote=fact.quote))
        return ExtractionResult(
            facts=tuple(facts),
            call_key=_call_key(request),
            model_id=DEMO_MODEL_ID,
            prompt_version=None,
            usage={"input_tokens": 0, "output_tokens": 0},
            cache_hit=False,
            duration_ms=round((time.perf_counter() - started) * 1000),
        )
