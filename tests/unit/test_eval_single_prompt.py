"""B1 single-prompt baseline against fake client objects: no network, no API key, no cost."""

import json
from pathlib import Path
from typing import Any, cast

import pytest

from priorauth.domain.enums import RunErrorCode
from priorauth.domain.policy import Policy
from priorauth.eval.baselines.single_prompt import APPROACH_ID, SinglePromptJudge
from priorauth.eval.pipeline import CASES_DIR, CaseInputs, leaf_ids, load_case, load_policy
from priorauth.llm.anthropic import FALLBACK_BETA
from priorauth.llm.cache import CacheMissError, CacheMode, ResponseCache

MODEL = "claude-opus-5-5"


# ------------------------------------------------------------------ fakes


class FakeMessage:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload

    def to_dict(self, mode: str = "python") -> dict[str, Any]:
        assert mode == "json"
        return json.loads(json.dumps(self.payload))  # type: ignore[no-any-return]


class FakeMessages:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> FakeMessage:
        self.calls.append(kwargs)
        return FakeMessage(self.payload)


class FakeBeta:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.messages = FakeMessages(payload)


class FakeClient:
    """Duck-typed stand-in for `anthropic.Anthropic`: `.messages` and `.beta.messages`."""

    def __init__(self, payload: dict[str, Any]) -> None:
        self.messages = FakeMessages(payload)
        self.beta = FakeBeta(payload)

    @property
    def hits(self) -> int:
        return len(self.messages.calls) + len(self.beta.messages.calls)


def response(
    body: dict[str, Any] | None = None,
    *,
    text: str | None = None,
    stop_reason: str = "end_turn",
) -> dict[str, Any]:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": MODEL,
        "content": [{"type": "text", "text": text if text is not None else json.dumps(body)}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 3000, "output_tokens": 400},
    }


def judge(client: FakeClient | None, **kwargs: Any) -> SinglePromptJudge:
    return SinglePromptJudge(cast(Any, client), model=MODEL, **kwargs)


# ------------------------------------------------------------------ fixtures


@pytest.fixture(scope="module")
def policy() -> Policy:
    return load_policy()


@pytest.fixture(scope="module")
def case() -> CaseInputs:
    return load_case(CASES_DIR / "case_001")


def first_segment(case: CaseInputs) -> tuple[str, str]:
    segment = case.documents[0].segments[0]
    return segment.marker, segment.text


def full_answer(case: CaseInputs, policy: Policy, status: str = "supported") -> dict[str, Any]:
    marker, text = first_segment(case)
    requirements: list[dict[str, Any]] = [
        {"requirement_id": leaf, "status": status, "quotes": [], "rationale": "r."}
        for leaf in leaf_ids(policy)
    ]
    requirements[0]["quotes"] = [
        {"segment_id": f"[{marker}]", "quote": text[: min(40, len(text))]},
        {"segment_id": marker, "quote": "This sentence appears in no document at all."},
    ]
    return {"requirements": requirements}


# ------------------------------------------------------------------ request


def test_request_carries_documents_requirements_and_case_context(
    case: CaseInputs, policy: Policy
) -> None:
    body = judge(None).build_request(case, policy)
    user = body["messages"][0]["content"]
    for leaf in leaf_ids(policy):
        assert f"- {leaf}:" in user
    for document in case.documents:
        for segment in document.segments:
            assert f"[{segment.marker}]" in user
    assert f"request date: {case.case.request_date.isoformat()}" in user
    assert "ordered knee side: left" in user
    assert body["output_config"]["effort"] == "medium"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "untrusted" in body["system"][0]["text"]


# ------------------------------------------------------------------ judged results


def test_statuses_taken_as_is_and_quotes_validated(case: CaseInputs, policy: Policy) -> None:
    client = FakeClient(response(full_answer(case, policy, status="conflicting")))
    result = judge(client).run_case(case, policy)

    assert result.error_code is None
    assert set(result.predicted) == set(leaf_ids(policy))
    assert all(v == "conflicting" for v in result.predicted.values())  # wrong, but as-is
    assert result.citations.exact == 1
    assert result.citations.not_found == 1
    assert result.citations.emitted == 1
    assert result.citations.emitted_invalid == 0
    assert result.facts_returned == 2
    assert result.facts_valid == 1
    first = next(f for f in result.findings if f["requirement_id"] == leaf_ids(policy)[0])
    assert first["supports"] == [first_segment(case)[0]]
    assert first["rationale"] == "r."
    assert len(result.calls) == 1
    call = result.calls[0]
    assert call.attempt == 0
    assert not call.cache_hit
    assert call.model_id == MODEL
    assert call.prompt_version == "single_prompt_v1"
    assert call.usage["input_tokens"] == 3000


def test_beta_fallback_path_is_used_by_default(case: CaseInputs, policy: Policy) -> None:
    client = FakeClient(response(full_answer(case, policy)))
    judge(client).run_case(case, policy)
    assert len(client.beta.messages.calls) == 1
    assert not client.messages.calls
    sent = client.beta.messages.calls[0]
    assert sent["betas"] == [FALLBACK_BETA]
    assert sent["fallbacks"] == "default"


def test_fallback_disabled_uses_plain_messages(case: CaseInputs, policy: Policy) -> None:
    client = FakeClient(response(full_answer(case, policy)))
    judge(client, refusal_fallback=False).run_case(case, policy)
    assert len(client.messages.calls) == 1
    assert not client.beta.messages.calls
    assert "betas" not in client.messages.calls[0]


def test_omitted_leaf_is_needs_review_and_unknown_ids_ignored(
    case: CaseInputs, policy: Policy
) -> None:
    answer = full_answer(case, policy)
    omitted = answer["requirements"].pop()["requirement_id"]
    answer["requirements"].append(
        {"requirement_id": "ZZ.9", "status": "supported", "quotes": [], "rationale": "x"}
    )
    result = judge(FakeClient(response(answer))).run_case(case, policy)
    assert result.predicted[omitted] == "needs_review"
    assert "ZZ.9" not in result.predicted
    finding = next(f for f in result.findings if f["requirement_id"] == omitted)
    assert finding["omitted"] is True
    assert result.calls[0].usage["omitted_requirements"] == [omitted]


# ------------------------------------------------------------------ errors


def test_refusal_reports_provider_refused_and_all_needs_review(
    case: CaseInputs, policy: Policy
) -> None:
    client = FakeClient(response(text="", stop_reason="refusal"))
    result = judge(client).run_case(case, policy)
    assert result.error_code == RunErrorCode.PROVIDER_REFUSED.value
    assert set(result.predicted) == set(leaf_ids(policy))
    assert set(result.predicted.values()) == {"needs_review"}
    assert result.citations.total == 0


def test_invalid_json_reports_extraction_invalid(case: CaseInputs, policy: Policy) -> None:
    client = FakeClient(response(text="{not json"))
    result = judge(client).run_case(case, policy)
    assert result.error_code == RunErrorCode.EXTRACTION_INVALID.value
    assert set(result.predicted.values()) == {"needs_review"}


def test_off_schema_status_reports_extraction_invalid(case: CaseInputs, policy: Policy) -> None:
    answer = full_answer(case, policy)
    answer["requirements"][0]["status"] = "approved"
    result = judge(FakeClient(response(answer))).run_case(case, policy)
    assert result.error_code == RunErrorCode.EXTRACTION_INVALID.value
    assert result.error_message is not None
    assert "approved" not in result.error_message


def test_no_client_and_no_cache_is_provider_unavailable(case: CaseInputs, policy: Policy) -> None:
    result = judge(None).run_case(case, policy)
    assert result.error_code == RunErrorCode.PROVIDER_UNAVAILABLE.value
    assert result.calls == ()


def test_refusal_is_not_recorded(case: CaseInputs, policy: Policy, tmp_path: Path) -> None:
    cache = ResponseCache(tmp_path, CacheMode.READ_WRITE)
    judge(FakeClient(response(text="", stop_reason="refusal")), cache=cache).run_case(case, policy)
    assert not list(tmp_path.glob("*.json"))


# ------------------------------------------------------------------ record / replay


def test_record_then_replay_without_client(
    case: CaseInputs, policy: Policy, tmp_path: Path
) -> None:
    client = FakeClient(response(full_answer(case, policy)))
    recorded = judge(client, cache=ResponseCache(tmp_path, CacheMode.READ_WRITE)).run_case(
        case, policy
    )
    assert client.hits == 1
    files = list(tmp_path.glob("*.json"))
    assert len(files) == 1
    meta = json.loads(files[0].read_text(encoding="utf-8"))["meta"]
    assert meta["approach"] == APPROACH_ID
    assert meta["schema_version"] == "single_prompt_v1"

    replayed = judge(None, cache=ResponseCache(tmp_path, CacheMode.READ)).run_case(case, policy)
    assert replayed.calls[0].cache_hit is True
    assert replayed.calls[0].call_key == recorded.calls[0].call_key
    assert replayed.predicted == recorded.predicted
    assert replayed.citations == recorded.citations
    assert replayed.findings == recorded.findings


def test_read_mode_miss_raises_and_never_calls_provider(
    case: CaseInputs, policy: Policy, tmp_path: Path
) -> None:
    client = FakeClient(response(full_answer(case, policy)))
    with pytest.raises(CacheMissError):
        judge(client, cache=ResponseCache(tmp_path, CacheMode.READ)).run_case(case, policy)
    assert client.hits == 0
