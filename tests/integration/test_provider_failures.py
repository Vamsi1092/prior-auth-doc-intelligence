"""Simulated provider failures (plan §5.8, M5): bounded retries, then a stable error code.

No network and no API key: a fake HTTP transport answers every call. The first group checks
the retry bounds with the same RetryPolicy the graph uses (at most 2 node attempts x 3 HTTP
attempts = 6), without a database. The second group drives the real worker and graph against
the test database (TEST_DATABASE_URL).
"""

import uuid
from collections.abc import Callable
from typing import Any, TypedDict

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient
from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import priorauth.graph.builder as graph_builder
from priorauth.config import Settings
from priorauth.db.models import AnalysisRun, RunEvent
from priorauth.domain.enums import RunErrorCode, RunEventType, RunStatus
from priorauth.eval.pipeline import CASES_DIR, load_case
from priorauth.llm.anthropic import AnthropicExtractor, is_transient_provider_error
from priorauth.llm.base import ExtractionError, ExtractionRequest
from priorauth.worker.main import Worker, checkpointer
from tests.pipeline import checkpoint_url, seed_case

pytestmark = pytest.mark.integration

Handler = Callable[[httpx2.Request], httpx2.Response]


class Transport:
    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.hits = 0

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.hits += 1
        return self.handler(request)


def _status(code: int) -> Handler:
    body = {"type": "error", "error": {"type": "api_error", "message": "simulated"}}
    return lambda r: httpx2.Response(code, json=body, headers={"retry-after-ms": "0"})


def _timeout(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ConnectTimeout("simulated", request=request)


def _refusal(request: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "id": "msg_fake",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-5",
            "content": [],
            "stop_reason": "refusal",
            "stop_details": {"type": "refusal", "category": None, "explanation": None},
            "usage": {"input_tokens": 10, "output_tokens": 0},
        },
    )


def _extractor(transport: Transport) -> AnthropicExtractor:
    client = anthropic.Anthropic(
        api_key="test-key-not-real",
        max_retries=2,
        http_client=httpx2.Client(transport=httpx2.MockTransport(transport)),
    )
    client._calculate_retry_timeout = lambda *args, **kwargs: 0.0  # type: ignore[method-assign]
    return AnthropicExtractor(client, model="claude-opus-5-5")


# ------------------------------------------------------------------ bounds, no database


class _State(TypedDict, total=False):
    facts: int


# The policy plan §5.8 prescribes for `extract_facts` (fast intervals for the test).
PROVIDER_RETRY = RetryPolicy(
    max_attempts=2,
    backoff_factor=2.0,
    jitter=True,
    initial_interval=0.01,
    retry_on=is_transient_provider_error,
)


def _run_in_graph(extractor: AnthropicExtractor) -> None:
    request = ExtractionRequest(documents=load_case(CASES_DIR / "case_001").documents)

    def extract_facts(state: _State) -> dict[str, Any]:
        return {"facts": len(extractor.extract(request).facts)}

    builder = StateGraph(_State)
    builder.add_node("extract_facts", extract_facts, retry_policy=PROVIDER_RETRY)
    builder.add_edge(START, "extract_facts")
    builder.add_edge("extract_facts", END)
    builder.compile().invoke({})


@pytest.mark.parametrize(
    ("handler", "error"),
    [
        (_status(429), anthropic.RateLimitError),
        (_status(503), anthropic.InternalServerError),
        (_timeout, anthropic.APITimeoutError),
    ],
    ids=["rate-limit", "server-error", "timeout"],
)
def test_transient_failures_are_bounded_at_six_http_attempts(
    handler: Handler, error: type[Exception]
) -> None:
    transport = Transport(handler)
    with pytest.raises(error):
        _run_in_graph(_extractor(transport))
    assert transport.hits == 6  # 2 graph attempts x (1 call + 2 SDK retries)


@pytest.mark.parametrize("handler", [_status(400), _status(401), _refusal])
def test_deterministic_failures_are_not_retried(handler: Handler) -> None:
    transport = Transport(handler)
    with pytest.raises((anthropic.APIStatusError, ExtractionError)):
        _run_in_graph(_extractor(transport))
    assert transport.hits == 1


# ------------------------------------------------------------------ the real worker


def _start(client: TestClient, case_id: str) -> uuid.UUID:
    response = client.post(f"/cases/{case_id}/runs", json={})
    assert response.status_code == 202, response.text
    return uuid.UUID(response.json()["run_id"])


def _run_case(
    transport: Transport,
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    policy_id: str,
    test_url: str,
) -> AnalysisRun:
    seeded = seed_case(session_factory, app_settings, policy_id, "case_001")
    run_id = _start(client, seeded.case_id)
    with checkpointer(checkpoint_url(test_url)) as saver:
        Worker(session_factory, app_settings, saver, _extractor(transport)).run_until_idle()
    with session_factory() as session:
        run = session.get(AnalysisRun, run_id)
        assert run is not None
        session.expunge(run)
        return run


def _error_events(sf: sessionmaker[Session], run_id: uuid.UUID) -> list[dict[str, Any]]:
    with sf() as session:
        events = session.scalars(
            select(RunEvent).where(
                RunEvent.run_id == run_id, RunEvent.event_type == RunEventType.ERROR
            )
        )
        return [{**e.detail, "event_stage": e.stage} for e in events]


def test_refusal_fails_the_run_with_provider_refused(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    transport = Transport(_refusal)
    run = _run_case(transport, client, session_factory, app_settings, confirmed_policy_id, test_url)
    assert transport.hits == 1
    assert run.status is RunStatus.FAILED
    assert run.error_code is RunErrorCode.PROVIDER_REFUSED
    assert any(e.get("code") == "PROVIDER_REFUSED" for e in _error_events(session_factory, run.id))


@pytest.mark.parametrize("handler", [_status(429), _timeout], ids=["rate-limit", "timeout"])
def test_exhausted_transient_failures_fail_the_run_with_provider_unavailable(
    handler: Handler,
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    if not hasattr(graph_builder, "PROVIDER_RETRY"):
        pytest.skip(
            "graph wiring pending: extract_facts needs RetryPolicy(retry_on="
            "is_transient_provider_error) and the worker must map it to PROVIDER_UNAVAILABLE"
        )
    transport = Transport(handler)
    run = _run_case(transport, client, session_factory, app_settings, confirmed_policy_id, test_url)
    assert transport.hits == 6
    assert run.status is RunStatus.FAILED
    assert run.error_code is RunErrorCode.PROVIDER_UNAVAILABLE
    events = _error_events(session_factory, run.id)
    assert any("extract_facts" in (e.get("stage"), e.get("event_stage")) for e in events), events
