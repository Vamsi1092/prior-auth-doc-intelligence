"""Anthropic implementation of `FactExtractor` (plan D1, D2, §5.5, §5.8).

- One call per packet with schema-enforced structured output (`output_config.format`) of
  `facts: list[FactLLM]`; effort is the only reasoning control (Opus 5.5 always thinks).
- A packet over the character budget is split by whole documents into several calls (FR-12),
  never truncated. Facts are merged in part order, then in the model's order.
- `stop_reason == "refusal"` -> `PROVIDER_REFUSED`; output that is truncated, unparseable or
  off-schema -> `EXTRACTION_INVALID`. Transient HTTP errors are retried by the SDK
  (`max_retries`); when they survive, the SDK error is raised unchanged so the graph's
  `RetryPolicy(retry_on=is_transient_provider_error)` decides.
- The server-side refusal fallback (beta) is on by default; the model that actually served
  each call is recorded from the response.
- Every response goes through the record/replay cache (`llm/cache.py`). The call key is the
  cache key, so it is deterministic for the same input, prompt, schema and settings.

Logs carry call keys, token counts and codes only; never document text or quotes.
"""

import hashlib
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, cast

import anthropic
import structlog
from pydantic import BaseModel, ConfigDict, ValidationError

from priorauth.domain.enums import RunErrorCode
from priorauth.domain.facts import FactLLM
from priorauth.llm.base import (
    DocumentInput,
    ExtractionError,
    ExtractionRequest,
    ExtractionResult,
    FeedbackItem,
)
from priorauth.llm.cache import CacheMissError, ResponseCache, cache_key, canonical_json
from priorauth.llm.prompts import (
    DEFAULT_PROMPT_VERSION,
    load_system_prompt,
    render_document,
    render_user_message,
)

PROVIDER: Final = "anthropic"
SCHEMA_VERSION: Final = "facts_v1"
FALLBACK_BETA: Final = "server-side-fallback-2026-07-01"
DEFAULT_MAX_TOKENS: Final = 16_000
DEFAULT_MAX_CHARS_PER_CALL: Final = 60_000

Effort = Literal["low", "medium", "high", "xhigh", "max"]
_EFFORTS: Final = ("low", "medium", "high", "xhigh", "max")
_TRUNCATED: Final = ("max_tokens", "model_context_window_exceeded")

log = structlog.get_logger(__name__)


class ExtractionOutput(BaseModel):
    """The structured-output schema: what one call returns."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    facts: list[FactLLM]


def output_schema() -> dict[str, Any]:
    """The JSON schema sent as `output_config.format`, in the subset the API accepts."""
    return anthropic.transform_schema(ExtractionOutput.model_json_schema())


# ------------------------------------------------------------------ retries (plan §5.8)


def is_transient_provider_error(exc: BaseException) -> bool:
    """True for failures worth another attempt: 408, 429, 5xx, timeouts, connection errors.

    Use as LangGraph's `RetryPolicy.retry_on` on `extract_facts`. Deterministic failures
    (other 4xx, `ExtractionError`, validation errors) are never retried.
    """
    if isinstance(exc, ExtractionError):
        return False
    if isinstance(exc, anthropic.APIConnectionError):  # includes APITimeoutError
        return True
    if isinstance(exc, anthropic.APIStatusError):
        return exc.status_code in (408, 429) or exc.status_code >= 500
    return isinstance(exc, TimeoutError | ConnectionError)


# ------------------------------------------------------------------ packet splitting (FR-12)


DocRef = tuple[str, DocumentInput]  # (doc_id rendered in the prompt, document)


def split_documents(documents: Sequence[DocRef], max_chars: int) -> list[list[DocRef]]:
    """Pack whole documents, in order, into parts whose rendered text fits `max_chars`.

    A document is never cut: one that alone exceeds the budget goes into a part of its own.
    """
    parts: list[list[DocRef]] = []
    current: list[DocRef] = []
    size = 0
    for ref in documents:
        length = len(render_document(ref[1], ref[0])) + 2  # plus the blank-line separator
        if current and size + length > max_chars:
            parts.append(current)
            current, size = [], 0
        current.append(ref)
        size += length
    if current:
        parts.append(current)
    return parts


def _feedback_by_part(
    parts: Sequence[Sequence[DocRef]], feedback: Sequence[FeedbackItem]
) -> list[list[FeedbackItem]]:
    """Each feedback item goes to the part holding its segment; unknown refs go to part 0."""
    owner: dict[str, int] = {}
    for index, part in enumerate(parts):
        for _, document in part:
            for segment in document.segments:
                owner.setdefault(segment.marker, index)
    grouped: list[list[FeedbackItem]] = [[] for _ in parts]
    for item in feedback:
        grouped[owner.get(item.segment_ref, 0)].append(item)
    return grouped


# ------------------------------------------------------------------ response interpretation


@dataclass(frozen=True)
class _CallOutcome:
    key: str
    facts: tuple[FactLLM, ...]
    usage: dict[str, Any]
    cache_hit: bool


def _usage_of(raw: dict[str, Any]) -> dict[str, Any]:
    usage = raw.get("usage") or {}
    iterations = usage.get("iterations") or []
    content = raw.get("content") or []
    return {
        "input_tokens": int(usage.get("input_tokens") or 0),
        "output_tokens": int(usage.get("output_tokens") or 0),
        "cache_read_input_tokens": int(usage.get("cache_read_input_tokens") or 0),
        "cache_creation_input_tokens": int(usage.get("cache_creation_input_tokens") or 0),
        "model": str(raw.get("model") or ""),
        "stop_reason": raw.get("stop_reason"),
        "served_by_fallback": any(
            isinstance(i, dict) and i.get("type") == "fallback_message" for i in iterations
        )
        or any(isinstance(b, dict) and b.get("type") == "fallback" for b in content),
    }


def _output_text(raw: dict[str, Any]) -> str:
    """The structured output: text blocks after the last fallback seam, if any."""
    content = [b for b in raw.get("content") or [] if isinstance(b, dict)]
    start = max((i + 1 for i, b in enumerate(content) if b.get("type") == "fallback"), default=0)
    return "".join(str(b.get("text", "")) for b in content[start:] if b.get("type") == "text")


def _normalize_marker(fact: FactLLM) -> FactLLM:
    marker = fact.segment_id.strip().strip("[]").strip()
    return fact if marker == fact.segment_id else fact.model_copy(update={"segment_id": marker})


def interpret_response(raw: dict[str, Any]) -> tuple[FactLLM, ...]:
    """Facts from a raw response, or an `ExtractionError` with a stable code."""
    stop_reason = raw.get("stop_reason")
    if stop_reason == "refusal":
        details = raw.get("stop_details") or {}
        category = details.get("category") if isinstance(details, dict) else None
        raise ExtractionError(
            RunErrorCode.PROVIDER_REFUSED,
            f"The provider declined the extraction request (category: {category or 'none'}).",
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
        output = ExtractionOutput.model_validate_json(text)
    except ValidationError as exc:
        # Error details can echo input values (document text), so only locations are kept.
        where = sorted({".".join(str(p) for p in e["loc"]) for e in exc.errors()})[:5]
        raise ExtractionError(
            RunErrorCode.EXTRACTION_INVALID,
            f"The structured output did not match the schema ({exc.error_count()} errors at "
            f"{', '.join(where) or 'the top level'}).",
        ) from None
    return tuple(_normalize_marker(f) for f in output.facts)


# ------------------------------------------------------------------ the extractor


class AnthropicExtractor:
    """`FactExtractor` backed by the Anthropic Messages API, with record/replay caching.

    `client` may be None only when every call is served from the cache (`read` mode).
    """

    def __init__(
        self,
        client: anthropic.Anthropic | None,
        *,
        model: str,
        effort: str = "medium",
        prompt_version: str = DEFAULT_PROMPT_VERSION,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        cache: ResponseCache | None = None,
        max_chars_per_call: int = DEFAULT_MAX_CHARS_PER_CALL,
        max_calls: int | None = None,
        refusal_fallback: bool = True,
    ) -> None:
        if effort not in _EFFORTS:
            raise ValueError(f"Unknown effort {effort!r}; expected one of {_EFFORTS}.")
        self._client = client
        self.model = model
        self.effort = cast(Effort, effort)
        self.prompt_version = prompt_version
        self.max_tokens = max_tokens
        self.cache = cache
        self.max_chars_per_call = max_chars_per_call
        self.max_calls = max_calls
        self.refusal_fallback = refusal_fallback
        self._system_prompt = load_system_prompt(prompt_version)
        self._schema = output_schema()

    # -------------------------------------------------------------- request

    def build_request(
        self, documents: Sequence[DocRef], feedback: Sequence[FeedbackItem] = ()
    ) -> dict[str, Any]:
        """The exact request body of one call; its canonical JSON feeds the cache key."""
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
            "messages": [{"role": "user", "content": render_user_message(documents, feedback)}],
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
        # The bodies are built to the SDK's TypedDict shapes; cast once instead of per field.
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

    # -------------------------------------------------------------- one call

    def _call(self, documents: Sequence[DocRef], feedback: Sequence[FeedbackItem]) -> _CallOutcome:
        body = self.build_request(documents, feedback)
        key = self.call_key_for(body)
        cache = self.cache
        entry = cache.get(key) if cache is not None else None
        if entry is not None:
            facts = interpret_response(entry.response)
            usage = {**_usage_of(entry.response), "recorded_duration_ms": entry.duration_ms}
            log.info("llm.call", call_key=key[:16], cache_hit=True, facts=len(facts))
            return _CallOutcome(key, facts, usage, cache_hit=True)
        if cache is not None and cache.reads and not cache.writes:
            raise CacheMissError(key, cache.cache_dir)

        started = time.perf_counter()
        raw = self._send(body)  # transient SDK errors propagate (plan §5.8)
        duration_ms = round((time.perf_counter() - started) * 1000)
        usage = _usage_of(raw)
        log.info(
            "llm.call",
            call_key=key[:16],
            cache_hit=False,
            model=usage["model"],
            stop_reason=usage["stop_reason"],
            input_tokens=usage["input_tokens"],
            output_tokens=usage["output_tokens"],
            duration_ms=duration_ms,
        )
        facts = interpret_response(raw)  # refusals and invalid output are never recorded
        if cache is not None:
            cache.put(
                key,
                response=raw,
                usage=usage,
                duration_ms=duration_ms,
                meta={
                    "provider": PROVIDER,
                    "model": self.model,
                    "effort": self.effort,
                    "prompt_version": self.prompt_version,
                    "schema_version": SCHEMA_VERSION,
                    "max_tokens": self.max_tokens,
                    "refusal_fallback": self.refusal_fallback,
                },
            )
        return _CallOutcome(key, facts, {**usage, "duration_ms": duration_ms}, cache_hit=False)

    # -------------------------------------------------------------- FactExtractor

    def extract(self, request: ExtractionRequest) -> ExtractionResult:
        started = time.perf_counter()
        refs: list[DocRef] = [(f"D{i}", d) for i, d in enumerate(request.documents, start=1)]
        parts = split_documents(refs, self.max_chars_per_call)
        feedback = _feedback_by_part(parts, request.feedback)
        if request.attempt > 0:
            # A re-extraction only revisits parts that have something to correct.
            plan = [(p, f) for p, f in zip(parts, feedback, strict=True) if f]
        else:
            plan = list(zip(parts, feedback, strict=True))
        if self.max_calls is not None and len(plan) > self.max_calls:
            raise ExtractionError(
                RunErrorCode.LIMIT_EXCEEDED,
                f"The packet needs {len(plan)} extraction calls; the limit is {self.max_calls}.",
            )

        outcomes = [self._call(part, items) for part, items in plan]
        facts = tuple(f for o in outcomes for f in o.facts)
        return ExtractionResult(
            facts=facts,
            call_key=_combined_key([o.key for o in outcomes], request.attempt),
            model_id=_model_id(outcomes, self.model),
            prompt_version=self.prompt_version,
            usage=_combined_usage(outcomes),
            cache_hit=bool(outcomes) and all(o.cache_hit for o in outcomes),
            duration_ms=round((time.perf_counter() - started) * 1000),
        )


def _combined_key(keys: Sequence[str], attempt: int) -> str:
    if len(keys) == 1:
        return keys[0]
    payload = canonical_json({"provider": PROVIDER, "attempt": attempt, "parts": list(keys)})
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _model_id(outcomes: Sequence[_CallOutcome], requested: str) -> str:
    served = sorted({str(o.usage.get("model") or "") for o in outcomes} - {""})
    return ",".join(served) if served else requested


_TOKEN_FIELDS: Final = (
    "input_tokens",
    "output_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
)


def _combined_usage(outcomes: Sequence[_CallOutcome]) -> dict[str, Any]:
    usage: dict[str, Any] = {
        name: sum(int(o.usage[name]) for o in outcomes) for name in _TOKEN_FIELDS
    }
    usage["llm_calls"] = sum(1 for o in outcomes if not o.cache_hit)
    usage["cache_hits"] = sum(1 for o in outcomes if o.cache_hit)
    usage["parts"] = [{"call_key": o.key, "cache_hit": o.cache_hit, **o.usage} for o in outcomes]
    return usage
