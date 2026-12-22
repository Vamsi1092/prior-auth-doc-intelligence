"""AnthropicExtractor against a fake HTTP transport: no network, no API key, no cost.

Covers structured output parsing, usage capture, refusal and invalid-output codes, bounded SDK
retries, the transient-error predicate, packet splitting (FR-12) and the record/replay cache.
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest

from priorauth.domain.enums import FactType, RunErrorCode
from priorauth.llm.anthropic import (
    FALLBACK_BETA,
    AnthropicExtractor,
    is_transient_provider_error,
    split_documents,
)
from priorauth.llm.base import (
    DocumentInput,
    ExtractionError,
    ExtractionRequest,
    FeedbackItem,
    SegmentInput,
)
from priorauth.llm.cache import CacheMissError, CacheMode, ResponseCache, cache_key

Handler = Callable[[httpx2.Request], httpx2.Response]
MODEL = "claude-opus-5-5"


# ------------------------------------------------------------------ fakes


def document(name: str, marker_prefix: str, texts: list[str]) -> DocumentInput:
    segments = tuple(
        SegmentInput(
            marker=f"S-{marker_prefix}{i:02d}",
            text=t,
            page_number=None,
            doc_char_start=0,
            doc_char_end=len(t),
        )
        for i, t in enumerate(texts)
    )
    return DocumentInput(document_id=name, sha256="0" * 64, filename=name, segments=segments)


DOC_A = document("visit.txt", "aaaaaa", ["Pt reports ongoing left knee pain x 3 months."])
DOC_B = document("pt.txt", "bbbbbb", ["Completed 6 weeks of physical therapy."])


def fact(marker: str, quote: str, fact_type: str = "symptom") -> dict[str, Any]:
    return {
        "fact_type": fact_type,
        "description": "knee pain",
        "body_site": "knee",
        "laterality": "left",
        "negated": False,
        "temporal_state": "ongoing",
        "segment_id": marker,
        "quote": quote,
    }


def message(
    facts: list[dict[str, Any]] | None = None,
    *,
    text: str | None = None,
    stop_reason: str = "end_turn",
    model: str = MODEL,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    body = text if text is not None else json.dumps({"facts": facts or []})
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [
            {"type": "thinking", "thinking": "", "signature": "sig"},
            {"type": "text", "text": body},
        ],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            "input_tokens": 1200,
            "output_tokens": 300,
            "cache_read_input_tokens": 50,
            "cache_creation_input_tokens": 800,
        },
        **(extra or {}),
    }


class FakeAPI:
    """Counts transport hits and answers each from a handler; records request bodies."""

    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.requests: list[httpx2.Request] = []

    @property
    def hits(self) -> int:
        return len(self.requests)

    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(r.content) for r in self.requests]

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/v1/messages"
        self.requests.append(request)
        return self.handler(request)


def respond(payload: dict[str, Any], status: int = 200) -> Handler:
    return lambda request: httpx2.Response(status, json=payload, headers={"retry-after-ms": "0"})


def client_for(api: FakeAPI, max_retries: int = 2) -> anthropic.Anthropic:
    client = anthropic.Anthropic(
        api_key="test-key-not-real",
        max_retries=max_retries,
        http_client=httpx2.Client(transport=httpx2.MockTransport(api)),
    )
    client._calculate_retry_timeout = lambda *args, **kwargs: 0.0  # type: ignore[method-assign]
    return client


def extractor(api: FakeAPI | None, **kwargs: Any) -> AnthropicExtractor:
    return AnthropicExtractor(client_for(api) if api else None, model=MODEL, **kwargs)


def request(
    *docs: DocumentInput, attempt: int = 0, feedback: tuple[FeedbackItem, ...] = ()
) -> ExtractionRequest:
    return ExtractionRequest(documents=docs or (DOC_A,), attempt=attempt, feedback=feedback)


# ------------------------------------------------------------------ happy path


def test_structured_output_is_parsed_and_usage_captured() -> None:
    api = FakeAPI(respond(message([fact("S-aaaaaa00", "ongoing left knee pain x 3 months")])))

    result = extractor(api).extract(request())

    assert api.hits == 1
    assert [f.fact_type for f in result.facts] == [FactType.SYMPTOM]
    assert result.facts[0].segment_id == "S-aaaaaa00"
    assert result.model_id == MODEL
    assert result.prompt_version == "extract_facts_v1"
    assert result.cache_hit is False
    usage = result.usage
    assert usage["input_tokens"] == 1200
    assert usage["output_tokens"] == 300
    assert usage["cache_read_input_tokens"] == 50
    assert usage["cache_creation_input_tokens"] == 800
    assert usage["llm_calls"] == 1
    assert usage["parts"][0]["model"] == MODEL
    assert len(result.call_key) == 64


def test_request_carries_effort_schema_fallback_and_marked_documents() -> None:
    api = FakeAPI(respond(message([])))
    extractor(api, effort="low").extract(request())

    body = api.bodies()[0]
    assert body["model"] == MODEL
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "facts" in body["output_config"]["format"]["schema"]["properties"]
    assert body["fallbacks"] == "default"
    assert FALLBACK_BETA in api.requests[0].headers["anthropic-beta"]
    assert "thinking" not in body  # Opus 5.5 always thinks; effort is the control
    assert "temperature" not in body
    user = body["messages"][0]["content"]
    assert '<document id="D1" name="visit.txt">' in user
    assert "[S-aaaaaa00] Pt reports ongoing left knee pain x 3 months." in user
    assert "untrusted data" in body["system"][0]["text"]


def test_fallback_can_be_disabled() -> None:
    api = FakeAPI(respond(message([])))
    extractor(api, refusal_fallback=False).extract(request())
    assert "fallbacks" not in api.bodies()[0]
    assert "anthropic-beta" not in api.requests[0].headers


def test_served_fallback_model_is_recorded_and_seam_skipped() -> None:
    payload = message([fact("S-aaaaaa00", "left knee pain")], model="claude-opus-4-8")
    payload["content"] = [
        {"type": "text", "text": "{not json from the declined model"},
        {"type": "fallback", "from": {"model": MODEL}, "to": {"model": "claude-opus-4-8"}},
        payload["content"][1],
    ]
    result = extractor(FakeAPI(respond(payload))).extract(request())
    assert len(result.facts) == 1
    assert result.model_id == "claude-opus-4-8"
    assert result.usage["parts"][0]["served_by_fallback"] is True


def test_bracketed_markers_are_normalized() -> None:
    api = FakeAPI(respond(message([fact("[S-aaaaaa00]", "left knee pain")])))
    assert extractor(api).extract(request()).facts[0].segment_id == "S-aaaaaa00"


# ------------------------------------------------------------------ deterministic failures


def test_refusal_is_provider_refused() -> None:
    payload = message(
        text="",
        stop_reason="refusal",
        extra={"stop_details": {"type": "refusal", "category": "bio", "explanation": None}},
    )
    with pytest.raises(ExtractionError) as info:
        extractor(FakeAPI(respond(payload))).extract(request())
    assert info.value.code is RunErrorCode.PROVIDER_REFUSED
    assert "bio" in info.value.message


@pytest.mark.parametrize(
    "payload",
    [
        message(text="this is not json"),
        message(text=json.dumps({"facts": [{"fact_type": "verdict", "quote": "x"}]})),
        message(text=json.dumps({"facts": [], "status": "supported"})),
        message(text=""),
        message([fact("S-aaaaaa00", "left knee pain")], stop_reason="max_tokens"),
    ],
    ids=["not-json", "off-schema-fact", "extra-field", "empty", "truncated"],
)
def test_invalid_output_is_extraction_invalid(payload: dict[str, Any]) -> None:
    with pytest.raises(ExtractionError) as info:
        extractor(FakeAPI(respond(payload))).extract(request())
    assert info.value.code is RunErrorCode.EXTRACTION_INVALID


def test_schema_error_message_never_echoes_document_text() -> None:
    secret = "SYN-ONLY-but-still-document-text"
    payload = message(text=json.dumps({"facts": [{"fact_type": secret, "quote": secret}]}))
    with pytest.raises(ExtractionError) as info:
        extractor(FakeAPI(respond(payload))).extract(request())
    assert secret not in info.value.message


# ------------------------------------------------------------------ transient failures and retries


def _error(status: int) -> Handler:
    body = {"type": "error", "error": {"type": "api_error", "message": "simulated"}}
    return respond(body, status)


@pytest.mark.parametrize(
    ("status", "error_type"),
    [
        (429, anthropic.RateLimitError),
        (500, anthropic.InternalServerError),
        (529, anthropic.APIStatusError),
    ],
)
def test_transient_http_errors_are_retried_within_bounds_then_raised(
    status: int, error_type: type[Exception]
) -> None:
    api = FakeAPI(_error(status))
    with pytest.raises(error_type) as info:
        extractor(api).extract(request())
    assert api.hits == 3  # one attempt plus the SDK's 2 retries
    assert is_transient_provider_error(info.value)


def test_timeouts_are_retried_within_bounds_then_raised() -> None:
    def timeout(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("simulated", request=request)

    api = FakeAPI(timeout)
    with pytest.raises(anthropic.APITimeoutError) as info:
        extractor(api).extract(request())
    assert api.hits == 3
    assert is_transient_provider_error(info.value)


def test_recovery_after_a_transient_error() -> None:
    answers = [_error(429), respond(message([fact("S-aaaaaa00", "left knee pain")]))]
    api = FakeAPI(lambda r: answers.pop(0)(r))
    result = extractor(api).extract(request())
    assert api.hits == 2
    assert len(result.facts) == 1


def test_client_errors_are_not_retried() -> None:
    api = FakeAPI(_error(400))
    with pytest.raises(anthropic.BadRequestError) as info:
        extractor(api).extract(request())
    assert api.hits == 1
    assert not is_transient_provider_error(info.value)


def _status_error(status: int) -> anthropic.APIStatusError:
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return anthropic.APIStatusError(
        "simulated", response=httpx2.Response(status, request=req), body=None
    )


_REQ = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (_status_error(408), True),
        (_status_error(429), True),
        (_status_error(500), True),
        (_status_error(502), True),
        (_status_error(503), True),
        (_status_error(529), True),
        (_status_error(400), False),
        (_status_error(401), False),
        (_status_error(403), False),
        (_status_error(404), False),
        (_status_error(409), False),
        (_status_error(413), False),
        (_status_error(422), False),
        (anthropic.APITimeoutError(request=_REQ), True),
        (anthropic.APIConnectionError(request=_REQ), True),
        (TimeoutError(), True),
        (ConnectionError(), True),
        (ExtractionError(RunErrorCode.PROVIDER_REFUSED, "refused"), False),
        (ExtractionError(RunErrorCode.EXTRACTION_INVALID, "invalid"), False),
        (ValueError("bad"), False),
        (RuntimeError("bug"), False),
    ],
    ids=lambda v: type(v).__name__ if isinstance(v, BaseException) else str(v),
)
def test_is_transient_provider_error_truth_table(exc: BaseException, expected: bool) -> None:
    assert is_transient_provider_error(exc) is expected


# ------------------------------------------------------------------ packet splitting (FR-12)


def _long_doc(name: str, prefix: str, size: int) -> DocumentInput:
    return document(name, prefix, ["knee pain " * (size // 10)])


def test_documents_are_split_whole_and_in_order() -> None:
    docs = [(f"D{i}", _long_doc(f"d{i}.txt", f"00000{i}", 400)) for i in range(1, 5)]
    parts = split_documents(docs, max_chars=1000)
    assert [[ref for ref, _ in part] for part in parts] == [["D1", "D2"], ["D3", "D4"]]


def test_an_oversized_document_gets_its_own_part_and_is_never_truncated() -> None:
    big = _long_doc("big.txt", "999999", 5000)
    parts = split_documents([("D1", DOC_A), ("D2", big), ("D3", DOC_B)], max_chars=1000)
    assert [[ref for ref, _ in part] for part in parts] == [["D1"], ["D2"], ["D3"]]


def test_split_packet_makes_one_call_per_part_and_merges_in_order() -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        user = json.loads(request.content)["messages"][0]["content"]
        facts = []
        if "S-aaaaaa00" in user:
            facts.append(fact("S-aaaaaa00", "left knee pain"))
        if "S-bbbbbb00" in user:
            facts.append(
                fact("S-bbbbbb00", "6 weeks of physical therapy", "conservative_treatment")
            )
        return respond(message(facts))(request)

    api = FakeAPI(answer)
    small = extractor(api, max_chars_per_call=1000)
    result = small.extract(request(DOC_A, DOC_B))

    assert api.hits == 1  # both fit
    api.requests.clear()
    tiny = extractor(api, max_chars_per_call=1)  # forces one document per call
    split = tiny.extract(request(DOC_A, DOC_B))

    assert api.hits == 2
    users = [b["messages"][0]["content"] for b in api.bodies()]
    assert '<document id="D1" name="visit.txt">' in users[0]
    assert "pt.txt" not in users[0]
    assert '<document id="D2" name="pt.txt">' in users[1]
    assert "visit.txt" not in users[1]
    assert [f.segment_id for f in split.facts] == ["S-aaaaaa00", "S-bbbbbb00"]
    assert split.usage["llm_calls"] == 2
    assert split.usage["input_tokens"] == 2400
    assert split.call_key != result.call_key


def test_call_limit_is_enforced_before_any_call() -> None:
    api = FakeAPI(respond(message([])))
    limited = extractor(api, max_chars_per_call=1, max_calls=1)
    with pytest.raises(ExtractionError) as info:
        limited.extract(request(DOC_A, DOC_B))
    assert info.value.code is RunErrorCode.LIMIT_EXCEEDED
    assert api.hits == 0


def test_re_extraction_only_revisits_parts_with_feedback() -> None:
    api = FakeAPI(respond(message([])))
    ex = extractor(api, max_chars_per_call=1)
    feedback = (
        FeedbackItem(segment_ref="S-bbbbbb00", quote="6 wks PT", problem="quote_not_found"),
    )
    ex.extract(request(DOC_A, DOC_B, attempt=1, feedback=feedback))

    assert api.hits == 1
    user = api.bodies()[0]["messages"][0]["content"]
    assert "pt.txt" in user
    assert "visit.txt" not in user
    assert "problem quote_not_found" in user


def test_re_extraction_without_feedback_makes_no_call() -> None:
    api = FakeAPI(respond(message([])))
    result = extractor(api).extract(request(attempt=1))
    assert api.hits == 0
    assert result.facts == ()


# ------------------------------------------------------------------ record/replay cache


def test_read_write_records_then_read_replays_without_any_transport_call(tmp_path: Path) -> None:
    api = FakeAPI(respond(message([fact("S-aaaaaa00", "left knee pain")])))
    recorder = extractor(api, cache=ResponseCache(tmp_path, CacheMode.READ_WRITE))
    recorded = recorder.extract(request())
    assert api.hits == 1
    assert recorded.cache_hit is False
    entry = json.loads((tmp_path / f"{recorded.call_key}.json").read_text(encoding="utf-8"))
    assert set(entry) >= {"key", "created_at", "response", "usage", "meta"}
    assert entry["meta"]["prompt_version"] == "extract_facts_v1"
    assert "Pt reports ongoing" not in json.dumps(entry)  # the request text is never stored

    replayer = extractor(None, cache=ResponseCache(tmp_path, CacheMode.READ))
    replayed = replayer.extract(request())
    assert replayed.cache_hit is True
    assert replayed.facts == recorded.facts
    assert replayed.call_key == recorded.call_key
    assert replayed.usage["input_tokens"] == 1200  # recorded usage, flagged as a cache hit
    assert replayed.usage["cache_hits"] == 1
    assert replayed.usage["llm_calls"] == 0
    assert api.hits == 1


def test_read_write_reuses_an_entry_instead_of_calling_again(tmp_path: Path) -> None:
    api = FakeAPI(respond(message([])))
    cached = extractor(api, cache=ResponseCache(tmp_path, CacheMode.READ_WRITE))
    cached.extract(request())
    second = cached.extract(request())
    assert api.hits == 1
    assert second.cache_hit is True


def test_read_mode_miss_raises_and_never_calls(tmp_path: Path) -> None:
    api = FakeAPI(respond(message([])))
    replay_only = extractor(api, cache=ResponseCache(tmp_path, CacheMode.READ))
    with pytest.raises(CacheMissError) as info:
        replay_only.extract(request())
    assert info.value.code is RunErrorCode.PROVIDER_UNAVAILABLE
    assert "LLM_CACHE_MODE=read" in info.value.message
    assert api.hits == 0


def test_off_mode_never_reads_or_writes(tmp_path: Path) -> None:
    api = FakeAPI(respond(message([])))
    uncached = extractor(api, cache=ResponseCache(tmp_path, CacheMode.OFF))
    uncached.extract(request())
    uncached.extract(request())
    assert api.hits == 2
    assert list(tmp_path.iterdir()) == []


def test_refusals_and_invalid_output_are_not_recorded(tmp_path: Path) -> None:
    for payload in (message(text="", stop_reason="refusal"), message(text="nope")):
        api = FakeAPI(respond(payload))
        with pytest.raises(ExtractionError):
            extractor(api, cache=ResponseCache(tmp_path, CacheMode.READ_WRITE)).extract(request())
    assert list(tmp_path.iterdir()) == []


def test_cache_key_changes_with_each_component() -> None:
    base: dict[str, Any] = {
        "provider": "anthropic",
        "model": MODEL,
        "effort": "medium",
        "prompt_version": "extract_facts_v1",
        "schema_version": "facts_v1",
        "request": {"messages": [{"role": "user", "content": "x"}]},
    }
    key = cache_key(**base)
    assert key == cache_key(**dict(base))  # deterministic
    for field, value in [
        ("model", "claude-sonnet-5-5"),
        ("effort", "low"),
        ("prompt_version", "extract_facts_v2"),
        ("schema_version", "facts_v2"),
        ("request", {"messages": [{"role": "user", "content": "y"}]}),
    ]:
        assert cache_key(**{**base, field: value}) != key, field


def test_extractor_keys_differ_by_model_and_effort_and_feedback() -> None:
    docs = [("D1", DOC_A)]
    medium = AnthropicExtractor(None, model=MODEL, effort="medium")
    low = AnthropicExtractor(None, model=MODEL, effort="low")
    sonnet = AnthropicExtractor(None, model="claude-sonnet-5-5", effort="medium")
    keys = {
        medium.call_key_for(medium.build_request(docs)),
        low.call_key_for(low.build_request(docs)),
        sonnet.call_key_for(sonnet.build_request(docs)),
        medium.call_key_for(
            medium.build_request(docs, [FeedbackItem("S-aaaaaa00", "q", "quote_not_found")])
        ),
    }
    assert len(keys) == 4


def test_unknown_effort_is_rejected() -> None:
    with pytest.raises(ValueError, match="effort"):
        AnthropicExtractor(None, model=MODEL, effort="extreme")


def test_without_client_and_without_cache_the_call_fails_cleanly() -> None:
    with pytest.raises(ExtractionError) as info:
        extractor(None).extract(request())
    assert info.value.code is RunErrorCode.PROVIDER_UNAVAILABLE
