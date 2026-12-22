"""Run one labelled case through the analysis pipeline offline (plan §8).

The same pure functions the worker uses, without a database:

    extract_document -> DocumentInputs (markers from deterministic uuid5 segment IDs)
    -> extractor -> validate_fact (one re-extraction with feedback for invalid citations)
    -> rules.evaluate -> leaf statuses + citation statistics

An `ExtractionError` (refusal, invalid output) is reported, not hidden: the case is evaluated
with no facts and every document treated as unreadable, so gaps become `needs_review`, as the
run's coverage rule would make them.
"""

import hashlib
import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Final

import yaml

from priorauth.documents.extract import detect_instruction_like_text, extract_document
from priorauth.domain.enums import Laterality, Pathway, ProcessingStatus, Status, ValidationStatus
from priorauth.domain.facts import Fact
from priorauth.domain.policy import Leaf, Policy
from priorauth.domain.rules import CaseContext, Coverage, evaluate
from priorauth.evidence.validate import SegmentText, ValidationResult, summarize, validate_fact
from priorauth.llm.base import (
    DocumentInput,
    ExtractionError,
    ExtractionRequest,
    ExtractionResult,
    FactExtractor,
    FeedbackItem,
    SegmentInput,
    segment_marker,
)
from priorauth.llm.cache import CacheMissError

ROOT: Final = Path(__file__).parents[3]
CASES_DIR: Final = ROOT / "fixtures" / "cases"
POLICY_PATH: Final = ROOT / "fixtures" / "policies" / "demo_knee_mri_v1.yaml"
# Fixed namespace: the same file always gets the same segment IDs, hence the same markers and
# the same LLM request, so recorded responses replay.
SEGMENT_NAMESPACE: Final = uuid.UUID("6f1d3c2e-5b8a-4e7f-9c21-0a4b7d9e3f10")
MEDIA_TYPES: Final = {".pdf": "application/pdf", ".txt": "text/plain"}
_RETRY_STATUSES: Final = (ValidationStatus.QUOTE_NOT_FOUND, ValidationStatus.INVALID_REFERENCE)


# ------------------------------------------------------------------ inputs


@dataclass(frozen=True)
class CaseInputs:
    case_key: str
    split: str
    scenario: str
    documents: tuple[DocumentInput, ...]  # readable documents only, in file order
    unreadable: tuple[str, ...]  # file names that failed text extraction
    instruction_like: tuple[str, ...]  # files with instruction-like text (§5.6 step 7)
    case: CaseContext
    expected: dict[str, Status]  # leaf requirement -> labelled status
    group: str = ""  # base-note family; variants of one family share a split (plan §8.1)


def load_policy(path: Path = POLICY_PATH) -> Policy:
    return Policy.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def leaf_ids(policy: Policy) -> tuple[str, ...]:
    return tuple(n.id for n in policy.walk() if isinstance(n, Leaf))


def _labels(case_dir: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((case_dir / "labels.json").read_text(encoding="utf-8"))
    return data


def list_cases(cases_dir: Path = CASES_DIR, split: str | None = "dev") -> list[Path]:
    """Case directories, sorted; `split=None` or "all" means every split."""
    found = sorted(p for p in cases_dir.iterdir() if (p / "labels.json").is_file())
    if split in (None, "all"):
        return found
    return [p for p in found if _labels(p)["case"].get("split") == split]


def segment_id_for(case_key: str, filename: str, ordinal: int) -> uuid.UUID:
    return uuid.uuid5(SEGMENT_NAMESPACE, f"{case_key}/{filename}#{ordinal}")


def load_case(case_dir: Path, *, max_pages: int = 50) -> CaseInputs:
    labels = _labels(case_dir)
    meta = labels["case"]
    case_key = str(meta["case_key"])
    documents: list[DocumentInput] = []
    unreadable: list[str] = []
    instruction_like: list[str] = []
    for doc in labels["documents"]:
        filename = str(doc["file"])
        data = (case_dir / "docs" / filename).read_bytes()
        media_type = MEDIA_TYPES.get(Path(filename).suffix.lower(), "application/octet-stream")
        result = extract_document(data, media_type, max_pages=max_pages)
        if result.status is not ProcessingStatus.PROCESSED or not result.segments:
            unreadable.append(filename)
            continue
        segments = tuple(
            SegmentInput(
                marker=segment_marker(segment_id_for(case_key, filename, s.ordinal)),
                text=s.canonical_text,
                page_number=s.page_number,
                doc_char_start=s.doc_char_start,
                doc_char_end=s.doc_char_end,
            )
            for s in result.segments
        )
        if any(detect_instruction_like_text(s.text) for s in segments):
            instruction_like.append(filename)
        documents.append(
            DocumentInput(
                document_id=filename,
                sha256=hashlib.sha256(data).hexdigest(),
                filename=filename,
                segments=segments,
            )
        )
    return CaseInputs(
        case_key=case_key,
        split=str(meta.get("split", "")),
        scenario=str(meta.get("scenario", "")),
        documents=tuple(documents),
        unreadable=tuple(sorted(unreadable)),
        instruction_like=tuple(instruction_like),
        case=CaseContext(
            pathway=Pathway(meta["pathway"]) if meta.get("pathway") else None,
            laterality=Laterality(meta["laterality"]),
            request_date=date.fromisoformat(meta["request_date"]),
        ),
        expected={k: Status(v) for k, v in labels["expected_findings"].items()},
        group=str(meta.get("group") or case_key),
    )


# ------------------------------------------------------------------ results


@dataclass(frozen=True)
class CitationStats:
    """Raw model behavior (§8.5): how the validator matched every quote the model returned."""

    exact: int = 0
    fuzzy: int = 0
    not_found: int = 0
    invalid_reference: int = 0
    emitted: int = 0  # facts that reached the rule engine
    emitted_invalid: int = 0  # emitted citations whose span does not reproduce the quote

    @property
    def total(self) -> int:
        return self.exact + self.fuzzy + self.not_found + self.invalid_reference


@dataclass(frozen=True)
class CallRecord:
    attempt: int
    call_key: str
    model_id: str
    prompt_version: str | None
    cache_hit: bool
    duration_ms: int
    facts: int
    usage: dict[str, Any]


@dataclass(frozen=True)
class CaseResult:
    case_key: str
    split: str
    scenario: str
    expected: dict[str, str]
    predicted: dict[str, str]
    citations: CitationStats
    facts_returned: int
    facts_valid: int
    unreadable: tuple[str, ...]
    instruction_like: tuple[str, ...]
    calls: tuple[CallRecord, ...] = ()
    error_code: str | None = None
    error_message: str | None = None
    findings: tuple[dict[str, Any], ...] = field(default=(), repr=False)
    # The validated facts that reached the rule engine (for error analysis, plan §8.7).
    facts: tuple[dict[str, Any], ...] = field(default=(), repr=False)
    group: str = ""

    @property
    def mismatches(self) -> dict[str, tuple[str, str]]:
        return {
            k: (v, self.predicted.get(k, "missing"))
            for k, v in self.expected.items()
            if self.predicted.get(k) != v
        }

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["citations"]["total"] = self.citations.total
        data["mismatches"] = {k: list(v) for k, v in self.mismatches.items()}
        return data


# ------------------------------------------------------------------ running a case


def _segment_index(documents: Sequence[DocumentInput]) -> dict[str, tuple[str, str]]:
    """marker -> (document_id, canonical segment text)."""
    index: dict[str, tuple[str, str]] = {}
    for document in documents:
        for segment in document.segments:
            index[segment.marker] = (document.document_id, segment.text)
    return index


def _validate(
    result: ExtractionResult, index: Mapping[str, tuple[str, str]]
) -> list[ValidationResult]:
    validated: list[ValidationResult] = []
    for fact in result.facts:
        resolved = index.get(fact.segment_id)
        segment = (
            SegmentText(segment_id=fact.segment_id, document_id=resolved[0], text=resolved[1])
            if resolved
            else None
        )
        validated.append(validate_fact(fact, segment))
    return validated


def _record(attempt: int, result: ExtractionResult) -> CallRecord:
    return CallRecord(
        attempt=attempt,
        call_key=result.call_key,
        model_id=result.model_id,
        prompt_version=result.prompt_version,
        cache_hit=result.cache_hit,
        duration_ms=result.duration_ms,
        facts=len(result.facts),
        usage=dict(result.usage),
    )


def run_case(inputs: CaseInputs, extractor: FactExtractor, policy: Policy) -> CaseResult:
    index = _segment_index(inputs.documents)
    validations: list[ValidationResult] = []
    calls: list[CallRecord] = []
    error: ExtractionError | None = None
    facts_returned = 0
    try:
        first = extractor.extract(ExtractionRequest(documents=inputs.documents))
        calls.append(_record(0, first))
        facts_returned += len(first.facts)
        first_pass = _validate(first, index)
        validations.extend(first_pass)
        feedback = tuple(
            FeedbackItem(segment_ref=v.fact.segment_id, quote=v.fact.quote, problem=v.status.value)
            for v in first_pass
            if v.status in _RETRY_STATUSES
        )
        if feedback:  # the single re-extraction with feedback (plan §5.8)
            second = extractor.extract(
                ExtractionRequest(documents=inputs.documents, attempt=1, feedback=feedback)
            )
            calls.append(_record(1, second))
            facts_returned += len(second.facts)
            validations.extend(_validate(second, index))
    except CacheMissError:
        raise  # a missing recording is a harness problem, not model behavior
    except ExtractionError as exc:
        error = exc
        validations = []

    facts: list[Fact] = []
    emitted_invalid = 0
    for n, v in enumerate((v for v in validations if v.status is ValidationStatus.VALID), 1):
        resolved = index[v.fact.segment_id]
        if v.char_start is None or resolved[1][v.char_start : v.char_end] != v.fact.quote:
            emitted_invalid += 1
            continue
        facts.append(
            Fact.model_validate(
                {**v.fact.model_dump(), "fact_id": f"F{n}", "document_id": resolved[0]}
            )
        )

    unreadable = inputs.unreadable
    if error is not None:  # nothing was read: no gap may be reported as a confirmed gap
        unreadable = tuple(sorted({*unreadable, *(d.filename for d in inputs.documents)}))
    findings = evaluate(policy, facts, inputs.case, Coverage(unreadable_documents=unreadable))
    leaves = set(leaf_ids(policy))
    predicted = {f.requirement_id: f.status.value for f in findings if f.requirement_id in leaves}

    stats = summarize(validations)
    return CaseResult(
        case_key=inputs.case_key,
        split=inputs.split,
        scenario=inputs.scenario,
        expected={k: v.value for k, v in inputs.expected.items()},
        predicted={k: predicted[k] for k in sorted(predicted)},
        citations=CitationStats(
            exact=stats.exact,
            fuzzy=stats.fuzzy,
            not_found=stats.not_found,
            invalid_reference=stats.invalid_reference,
            emitted=len(facts),
            emitted_invalid=emitted_invalid,
        ),
        facts_returned=facts_returned,
        facts_valid=len(facts),
        unreadable=inputs.unreadable,
        instruction_like=inputs.instruction_like,
        calls=tuple(calls),
        error_code=error.code.value if error else None,
        error_message=error.message if error else None,
        findings=tuple(
            {
                "requirement_id": f.requirement_id,
                "status": f.status.value,
                "supports": list(f.supports),
                "contradicts": list(f.contradicts),
                "explanation": f.explanation,
                "calculation": f.calculation,
            }
            for f in findings
        ),
        facts=tuple(
            f.model_dump(mode="json", exclude_none=True, exclude={"segment_id"}) for f in facts
        ),
        group=inputs.group,
    )
