"""B1: the single-prompt baseline (plan §8.3). Comparison only; the product never does this.

The whole packet plus the requirement descriptions go to the model in **one call** per case
(no packet splitting: the eval packets are small, and splitting would change what the baseline
measures). The model returns, per requirement, a status, verbatim quotes with segment markers
and a one-sentence rationale, as schema-enforced structured output.

- **Statuses are taken as-is.** This is exactly the "LLM judges" design our architecture avoids
  (CLAUDE.md hard rules 2 and 3); it exists only to measure the difference.
- **Quotes go through the same mechanical citation checks** (`validate_fact`) for the citation
  metrics. `supports` lists only the markers of quotes that validated and reproduce exactly.
- **Omitted requirements:** a leaf the model did not return is predicted `needs_review` (nothing
  was judged, so no gap may be claimed), its finding carries `"omitted": True`, and the omitted
  IDs are listed in the call's `usage["omitted_requirements"]`. Unknown requirement IDs are
  ignored; for a duplicated ID the first entry wins.
- **Errors:** refusal -> `PROVIDER_REFUSED`; truncated, unparseable or off-schema output ->
  `EXTRACTION_INVALID`; no client and no recording -> `PROVIDER_UNAVAILABLE`. The case is then
  reported with that error code and every leaf `needs_review`. `CacheMissError` (read mode, no
  recording) is a harness problem and propagates; the provider is never called in read mode.
- Requests are cached like the extractor's (record/replay, `llm/cache.py`); only successful
  responses are recorded. The server-side refusal fallback (beta) is on by default.

Logs carry call keys, counts and codes only; never document text or quotes.
"""

import time
from collections.abc import Mapping, Sequence
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any, Final, cast

import anthropic
import structlog
from pydantic import BaseModel, ConfigDict, ValidationError

from priorauth.domain.enums import FactType, RunErrorCode, Status, ValidationStatus
from priorauth.domain.facts import FactLLM
from priorauth.domain.policy import Leaf, Policy
from priorauth.eval.pipeline import CallRecord, CaseInputs, CaseResult, CitationStats
from priorauth.evidence.validate import SegmentText, ValidationResult, summarize, validate_fact
from priorauth.llm.anthropic import (
    _EFFORTS,
    _TRUNCATED,
    FALLBACK_BETA,
    PROVIDER,
    _output_text,
    _usage_of,
)
from priorauth.llm.base import ExtractionError
from priorauth.llm.cache import CacheMissError, ResponseCache, cache_key
from priorauth.llm.prompts import render_document

APPROACH_ID: Final = "single_prompt"
SCHEMA_VERSION: Final = "single_prompt_v1"
DEFAULT_PROMPT_VERSION: Final = "single_prompt_v1"
_PROMPTS_DIR: Final = Path(__file__).parent / "prompts"

# Plain-language "what counts as evidence" (docs/policy-scope.md). Titles come from the policy.
REQUIREMENT_DESCRIPTIONS: Final[Mapping[str, str]] = {
    "NI.1": (
        "Applies to the non-injury persistent knee pain pathway. A note describes current "
        "(ongoing) knee symptoms. A symptom that is denied, planned or only historical does "
        "not count."
    ),
    "NI.2": (
        "Applies to the non-injury persistent knee pain pathway. One note states a treatment "
        "duration of at least 28 days (for example '4 weeks of physical therapy') for "
        "conservative treatment that is completed or ongoing. A month counts as 28 days. "
        "Durations of separate treatments are not added together, and a duration is never "
        "worked out from the gap between two notes."
    ),
    "NI.3": (
        "Applies to the non-injury persistent knee pain pathway. A note says how the symptoms "
        "responded to conservative treatment: improved, no improvement or worse."
    ),
    "NI.4": (
        "Applies to the non-injury persistent knee pain pathway. A knee X-ray report with an "
        "explicit date that is 0 to 60 days before the request date. An undated X-ray, an "
        "unreadable date, or a planned X-ray does not count."
    ),
    "NI.5": (
        "Applies to the non-injury persistent knee pain pathway. Notes about the knee "
        "(symptoms, examination, imaging) refer to the same side as the order. A note about "
        "the other knee makes this requirement conflicting."
    ),
    "AI.1": (
        "Applies only to the acute knee injury pathway. A note describes the knee injury and "
        "when it happened. When the case's pathway is non-injury persistent knee pain, this "
        "requirement is not applicable; when the pathway is unknown, it needs review."
    ),
}

log = structlog.get_logger(__name__)


# ------------------------------------------------------------------ output schema


class B1Quote(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    segment_id: str
    quote: str


class B1Requirement(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    requirement_id: str
    status: Status
    quotes: list[B1Quote]
    rationale: str


class B1Output(BaseModel):
    """The structured-output schema of the single call."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    requirements: list[B1Requirement]


def output_schema() -> dict[str, Any]:
    return anthropic.transform_schema(B1Output.model_json_schema())


@cache
def load_prompt(version: str = DEFAULT_PROMPT_VERSION) -> str:
    if not version.replace("_", "").isalnum():
        raise ValueError(f"Invalid prompt version {version!r}.")
    path = _PROMPTS_DIR / f"{version}.md"
    if not path.is_file():
        raise ValueError(f"Unknown prompt version {version!r}.")
    return path.read_text(encoding="utf-8").strip()


def interpret_response(raw: dict[str, Any]) -> B1Output:
    """The parsed output, or an `ExtractionError` with a stable code (no document text)."""
    stop_reason = raw.get("stop_reason")
    if stop_reason == "refusal":
        details = raw.get("stop_details") or {}
        category = details.get("category") if isinstance(details, dict) else None
        raise ExtractionError(
            RunErrorCode.PROVIDER_REFUSED,
            f"The provider declined the single-prompt request (category: {category or 'none'}).",
        )
    if stop_reason in _TRUNCATED:
        raise ExtractionError(
            RunErrorCode.EXTRACTION_INVALID,
            f"The structured output was cut off (stop_reason={stop_reason}).",
        )
    text = _output_text(raw)
    if not text.strip():
        raise ExtractionError(
            RunErrorCode.EXTRACTION_INVALID, "The response contained no structured output."
        )
    try:
        return B1Output.model_validate_json(text)
    except ValidationError as exc:
        where = sorted({".".join(str(p) for p in e["loc"]) for e in exc.errors()})[:5]
        raise ExtractionError(
            RunErrorCode.EXTRACTION_INVALID,
            f"The structured output did not match the schema ({exc.error_count()} errors at "
            f"{', '.join(where) or 'the top level'}).",
        ) from None


# ------------------------------------------------------------------ the judge


class SinglePromptJudge:
    """B1 runner: one structured-output call per case, statuses taken as-is.

    `client` may be None only when every call is served from the cache.
    """

    def __init__(
        self,
        client: anthropic.Anthropic | None,
        *,
        model: str,
        effort: str = "medium",
        cache: ResponseCache | None = None,
        max_tokens: int = 16_000,
        prompt_version: str = DEFAULT_PROMPT_VERSION,
        refusal_fallback: bool = True,
    ) -> None:
        if effort not in _EFFORTS:
            raise ValueError(f"Unknown effort {effort!r}; expected one of {_EFFORTS}.")
        self._client = client
        self.model = model
        self.effort = effort
        self.cache = cache
        self.max_tokens = max_tokens
        self.prompt_version = prompt_version
        self.refusal_fallback = refusal_fallback
        self._system_prompt = load_prompt(prompt_version)
        self._schema = output_schema()

    # -------------------------------------------------------------- request

    def render_user_message(self, inputs: CaseInputs, policy: Policy) -> str:
        parts = [
            render_document(document, f"D{i}")
            for i, document in enumerate(inputs.documents, start=1)
        ]
        unreadable = ", ".join(inputs.unreadable) if inputs.unreadable else "none"
        case = inputs.case
        parts.append(
            "<case>\n"
            f"pathway: {case.pathway.value if case.pathway else 'unknown'}\n"
            f"ordered knee side: {case.laterality.value}\n"
            f"request date: {case.request_date.isoformat()}\n"
            f"files that could not be read: {unreadable}\n"
            "</case>"
        )
        lines = ["<requirements>"]
        for leaf in _leaves(policy):
            description = REQUIREMENT_DESCRIPTIONS.get(leaf.id, leaf.title)
            lines.append(f"- {leaf.id}: {leaf.title}. {description}")
        lines.append("</requirements>")
        parts.append("\n".join(lines))
        parts.append("Assess every requirement listed above.")
        return "\n\n".join(parts)

    def build_request(self, inputs: CaseInputs, policy: Policy) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": [
                {
                    "type": "text",
                    "text": self._system_prompt,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            "messages": [{"role": "user", "content": self.render_user_message(inputs, policy)}],
            "output_config": {
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": self._schema},
            },
        }
        if self.refusal_fallback:
            body["betas"] = [FALLBACK_BETA]
            body["fallbacks"] = "default"
        return body

    def call_key_for(self, body: dict[str, Any]) -> str:
        return cache_key(
            provider=PROVIDER,
            model=self.model,
            effort=self.effort,
            prompt_version=self.prompt_version,
            schema_version=SCHEMA_VERSION,
            request=body,
        )

    def _send(self, body: dict[str, Any]) -> dict[str, Any]:
        if self._client is None:
            raise ExtractionError(
                RunErrorCode.PROVIDER_UNAVAILABLE,
                "No provider client is configured (replay-only mode) and the response is "
                "not cached.",
            )
        kwargs: dict[str, Any] = {
            "model": body["model"],
            "max_tokens": body["max_tokens"],
            "system": body["system"],
            "messages": body["messages"],
            "output_config": body["output_config"],
        }
        if self.refusal_fallback:
            beta = self._client.beta.messages.create(
                **kwargs, betas=body["betas"], fallbacks=body["fallbacks"]
            )
            return cast(dict[str, Any], beta.to_dict(mode="json"))
        message = self._client.messages.create(**kwargs)
        return cast(dict[str, Any], message.to_dict(mode="json"))

    # -------------------------------------------------------------- one case

    def run_case(self, inputs: CaseInputs, policy: Policy) -> CaseResult:
        leaves = [leaf.id for leaf in _leaves(policy)]
        body = self.build_request(inputs, policy)
        key = self.call_key_for(body)
        started = time.perf_counter()

        raw: dict[str, Any] | None = None
        cache_hit = False
        recorded_ms: int | None = None
        entry = self.cache.get(key) if self.cache is not None else None
        try:
            if entry is not None:
                raw, cache_hit, recorded_ms = entry.response, True, entry.duration_ms
            elif self.cache is not None and self.cache.reads and not self.cache.writes:
                raise CacheMissError(key, self.cache.cache_dir)
            else:
                raw = self._send(body)  # transient SDK errors propagate
            output = interpret_response(raw)
        except CacheMissError:
            raise
        except ExtractionError as exc:
            duration_ms = round((time.perf_counter() - started) * 1000)
            log.info("b1.call", call_key=key[:16], cache_hit=cache_hit, error=exc.code.value)
            calls = (
                (self._record(key, raw, duration_ms, recorded_ms, quotes=0, omitted=()),)
                if raw is not None
                else ()
            )
            return _error_result(inputs, leaves, exc, calls)

        duration_ms = round((time.perf_counter() - started) * 1000)
        if not cache_hit and self.cache is not None:
            usage = _usage_of(raw)
            self.cache.put(
                key,
                response=raw,
                usage=usage,
                duration_ms=duration_ms,
                meta={
                    "approach": APPROACH_ID,
                    "provider": PROVIDER,
                    "model": self.model,
                    "effort": self.effort,
                    "prompt_version": self.prompt_version,
                    "schema_version": SCHEMA_VERSION,
                    "max_tokens": self.max_tokens,
                    "refusal_fallback": self.refusal_fallback,
                },
            )

        result = _judged_result(inputs, leaves, output)
        omitted = tuple(f["requirement_id"] for f in result.findings if f.get("omitted"))
        record = self._record(
            key, raw, duration_ms, recorded_ms, quotes=result.facts_returned, omitted=omitted
        )
        log.info(
            "b1.call",
            call_key=key[:16],
            cache_hit=cache_hit,
            quotes=result.facts_returned,
            quotes_valid=result.facts_valid,
            omitted=len(omitted),
        )
        return replace(result, calls=(record,))

    def _record(
        self,
        key: str,
        raw: dict[str, Any],
        duration_ms: int,
        recorded_ms: int | None,
        *,
        quotes: int,
        omitted: Sequence[str],
    ) -> CallRecord:
        cache_hit = recorded_ms is not None
        usage = _usage_of(raw)
        usage["llm_calls"] = 0 if cache_hit else 1
        usage["cache_hits"] = 1 if cache_hit else 0
        usage["omitted_requirements"] = list(omitted)
        if recorded_ms is not None:
            usage["recorded_duration_ms"] = recorded_ms
        return CallRecord(
            attempt=0,
            call_key=key,
            model_id=str(usage.get("model") or self.model),
            prompt_version=self.prompt_version,
            cache_hit=cache_hit,
            duration_ms=duration_ms,
            facts=quotes,
            usage=usage,
        )


# ------------------------------------------------------------------ helpers


def _leaves(policy: Policy) -> list[Leaf]:
    return [n for n in policy.walk() if isinstance(n, Leaf)]


def _segment_index(inputs: CaseInputs) -> dict[str, tuple[str, str]]:
    index: dict[str, tuple[str, str]] = {}
    for document in inputs.documents:
        for segment in document.segments:
            index[segment.marker] = (document.document_id, segment.text)
    return index


def _validate_quote(
    segment_id: str, quote: str, index: Mapping[str, tuple[str, str]]
) -> ValidationResult:
    marker = segment_id.strip().strip("[]").strip()
    fact = FactLLM(
        fact_type=FactType.OTHER_RELEVANT,
        description="b1 quote",
        segment_id=marker or "-",
        quote=quote or " ",  # an empty quote canonicalizes to "" -> QUOTE_NOT_FOUND
    )
    resolved = index.get(fact.segment_id)
    segment = (
        SegmentText(segment_id=fact.segment_id, document_id=resolved[0], text=resolved[1])
        if resolved
        else None
    )
    return validate_fact(fact, segment)


def _judged_result(inputs: CaseInputs, leaves: Sequence[str], output: B1Output) -> CaseResult:
    index = _segment_index(inputs)
    by_id: dict[str, B1Requirement] = {}
    for entry in output.requirements:
        if entry.requirement_id in leaves:  # unknown IDs are ignored
            by_id.setdefault(entry.requirement_id, entry)  # first entry wins

    validations: list[ValidationResult] = []
    emitted = emitted_invalid = 0
    predicted: dict[str, str] = {}
    findings: list[dict[str, Any]] = []
    for leaf_id in leaves:
        item = by_id.get(leaf_id)
        if item is None:
            predicted[leaf_id] = Status.NEEDS_REVIEW.value
            findings.append(
                {
                    "requirement_id": leaf_id,
                    "status": Status.NEEDS_REVIEW.value,
                    "supports": [],
                    "contradicts": [],
                    "rationale": None,
                    "omitted": True,
                }
            )
            continue
        supports: list[str] = []
        for quote in item.quotes:
            v = _validate_quote(quote.segment_id, quote.quote, index)
            validations.append(v)
            if v.status is not ValidationStatus.VALID:
                continue
            text = index[v.fact.segment_id][1]
            if v.char_start is None or text[v.char_start : v.char_end] != v.fact.quote:
                emitted_invalid += 1
                continue
            emitted += 1
            if v.fact.segment_id not in supports:
                supports.append(v.fact.segment_id)
        predicted[leaf_id] = item.status.value
        findings.append(
            {
                "requirement_id": leaf_id,
                "status": item.status.value,
                "supports": supports,
                "contradicts": [],
                "rationale": item.rationale,
            }
        )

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
            emitted=emitted,
            emitted_invalid=emitted_invalid,
        ),
        facts_returned=len(validations),
        facts_valid=emitted,
        unreadable=inputs.unreadable,
        instruction_like=inputs.instruction_like,
        findings=tuple(findings),
    )


def _error_result(
    inputs: CaseInputs,
    leaves: Sequence[str],
    error: ExtractionError,
    calls: tuple[CallRecord, ...],
) -> CaseResult:
    """Nothing was judged: every leaf is `needs_review`, never a claimed gap."""
    return CaseResult(
        case_key=inputs.case_key,
        split=inputs.split,
        scenario=inputs.scenario,
        expected={k: v.value for k, v in inputs.expected.items()},
        predicted=dict.fromkeys(sorted(leaves), Status.NEEDS_REVIEW.value),
        citations=CitationStats(),
        facts_returned=0,
        facts_valid=0,
        unreadable=inputs.unreadable,
        instruction_like=inputs.instruction_like,
        calls=calls,
        error_code=error.code.value,
        error_message=error.message,
        findings=tuple(
            {
                "requirement_id": leaf_id,
                "status": Status.NEEDS_REVIEW.value,
                "supports": [],
                "contradicts": [],
                "rationale": None,
            }
            for leaf_id in leaves
        ),
    )
