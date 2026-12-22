"""LLM mode end to end, with no network and no API key (go-live proof).

`EXECUTION_MODE=llm` settings drive the same code paths production uses:
API `POST /cases/{id}/runs` -> job -> real Worker (extractor built by `worker.main.make_extractor`
-> `llm.factory`) -> LangGraph + Postgres checkpointer -> validated facts -> findings.

The only fake is the HTTP transport under the official Anthropic client: `anthropic.Anthropic`
is wrapped so the client `llm.factory.make_client` builds uses an httpx `MockTransport`. The fake
provider reads the request the extractor really sent, maps each labelled quote of the fixture
to the `[S-xxxxxxxx]` marker of the segment that contains it, and answers with a schema-valid
structured response. So when the user adds a real key, only the transport changes.
"""

import json
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from priorauth.config import Settings, get_settings
from priorauth.db.models import AnalysisRun, ExtractedFact, FindingRow, RunEvent, WorkflowJob
from priorauth.domain.enums import (
    CaseLaterality,
    JobStatus,
    Pathway,
    Procedure,
    RunErrorCode,
    RunEventType,
    RunStatus,
    ValidationStatus,
)
from priorauth.llm.anthropic import AnthropicExtractor
from priorauth.llm.demo import DemoExtractor
from priorauth.services import cases
from priorauth.worker.main import Worker, checkpointer, make_extractor
from tests.pipeline import checkpoint_url, seed_case

pytestmark = pytest.mark.integration

MODEL = "claude-opus-5-5"
FAKE_KEY = "test-key-not-real"
USAGE = {
    "input_tokens": 5400,
    "output_tokens": 2100,
    "cache_read_input_tokens": 0,
    "cache_creation_input_tokens": 900,
}

# A small synthetic clinic note that is NOT a bundled fixture (demo mode cannot read it).
SYNTHETIC_NOTE = (
    "Synthetic clinic note for SYN-9001. Fictional patient, test data only.\n"
    "\n"
    "Patient reports persistent left knee pain for about 4 months.\n"
    "\n"
    "Completed 6 weeks of physical therapy with no improvement.\n"
)
SYNTHETIC_FACTS: list[tuple[str, dict[str, Any]]] = [
    (
        "persistent left knee pain for about 4 months",
        {
            "fact_type": "symptom",
            "description": "persistent left knee pain for about 4 months",
            "body_site": "knee",
            "laterality": "left",
            "temporal_state": "ongoing",
            "duration_text": "about 4 months",
            "duration": {"value": 4, "unit": "month"},
        },
    ),
]


# ------------------------------------------------------------------ the fake provider


def _segment_lines(user_message: str) -> dict[str, str]:
    """`marker -> segment text` from the rendered documents (`[S-xxxxxxxx] text` per line)."""
    lines: dict[str, str] = {}
    for line in user_message.splitlines():
        if line.startswith("[S-") and "] " in line:
            marker, text = line[1:].split("] ", 1)
            lines[marker] = text
    return lines


def _marker_for(quote: str, segments: Mapping[str, str]) -> str:
    wanted = " ".join(quote.split())
    found = [marker for marker, text in segments.items() if wanted in text]
    assert found, "a labelled quote is in no segment the extractor sent"
    return f"[{found[0]}]"  # bracketed on purpose: the extractor normalizes it


def _message(facts: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": "msg_fake_e2e",
        "type": "message",
        "role": "assistant",
        "model": MODEL,
        "content": [
            {"type": "thinking", "thinking": "", "signature": "sig"},
            {"type": "text", "text": json.dumps({"facts": facts})},
        ],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": USAGE,
    }


def _refusal() -> dict[str, Any]:
    return {
        "id": "msg_fake_refusal",
        "type": "message",
        "role": "assistant",
        "model": MODEL,
        "content": [],
        "stop_reason": "refusal",
        "stop_details": {"type": "refusal", "category": None, "explanation": None},
        "usage": {"input_tokens": 10, "output_tokens": 0},
    }


class FakeProvider:
    """Answers `POST /v1/messages` with facts that cite the markers it was actually sent."""

    def __init__(self, facts: Sequence[tuple[str, Mapping[str, Any]]], *, refuse: bool = False):
        self.facts = list(facts)
        self.refuse = refuse
        self.bodies: list[dict[str, Any]] = []
        self.headers: list[dict[str, str]] = []

    @property
    def hits(self) -> int:
        return len(self.bodies)

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/v1/messages", request.url.path
        body: dict[str, Any] = json.loads(request.content)
        self.bodies.append(body)
        self.headers.append({k.lower(): v for k, v in request.headers.items()})
        if self.refuse:
            return httpx2.Response(200, json=_refusal())
        segments = _segment_lines(body["messages"][0]["content"])
        facts = [
            {**label, "segment_id": _marker_for(quote, segments), "quote": quote}
            for quote, label in self.facts
        ]
        return httpx2.Response(200, json=_message(facts))


def labelled_facts(labels: Mapping[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """The fixture's labelled facts for documents that are expected to be readable."""
    readable = {d["file"] for d in labels["documents"] if d["expected_outcome"] == "processed"}
    return [(f["quote"], dict(f["label"])) for f in labels["facts"] if f["file"] in readable]


@pytest.fixture
def install_provider(monkeypatch: pytest.MonkeyPatch) -> Callable[[FakeProvider], None]:
    """Route every Anthropic client `llm.factory.make_client` builds to the fake provider."""
    real = anthropic.Anthropic

    def install(provider: FakeProvider) -> None:
        def build(**kwargs: Any) -> anthropic.Anthropic:
            assert "http_client" not in kwargs
            return real(
                **kwargs, http_client=httpx2.Client(transport=httpx2.MockTransport(provider))
            )

        monkeypatch.setattr(anthropic, "Anthropic", build)

    return install


# ------------------------------------------------------------------ settings and helpers


@pytest.fixture
def app_settings(tmp_path: Path) -> Settings:
    """Overrides the integration fixture: LLM mode for both the API and the worker."""
    return get_settings().model_copy(
        update={
            "storage_dir": tmp_path / "storage",
            "execution_mode": "llm",
            "llm_provider": "anthropic",
            "llm_model": MODEL,
            "anthropic_api_key": SecretStr(FAKE_KEY),
            "llm_cache_mode": "off",
            "llm_cache_dir": tmp_path / "llm-cache",
            "llm_max_retries": 0,
        }
    )


@pytest.fixture
def llm_worker(
    session_factory: sessionmaker[Session], test_url: str
) -> Iterator[Callable[[Settings], int]]:
    """Process every queued job with the extractor the production worker would build."""
    with checkpointer(checkpoint_url(test_url)) as saver:

        def process(settings: Settings) -> int:
            extractor = make_extractor(settings)
            assert isinstance(extractor, AnthropicExtractor)
            return Worker(session_factory, settings, saver, extractor).run_until_idle()

        yield process


def _start(client: TestClient, case_id: str) -> uuid.UUID:
    response = client.post(f"/cases/{case_id}/runs", json={})
    assert response.status_code == 202, response.text
    return uuid.UUID(response.json()["run_id"])


def _run(sf: sessionmaker[Session], run_id: uuid.UUID) -> AnalysisRun:
    with sf() as session:
        run = session.get(AnalysisRun, run_id)
        assert run is not None
        session.expunge(run)
        return run


def _events(sf: sessionmaker[Session], run_id: uuid.UUID, kind: RunEventType) -> list[RunEvent]:
    with sf() as session:
        rows = session.scalars(
            select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.event_type == kind)
        )
        events = list(rows)
        for event in events:
            session.expunge(event)
        return events


def _statuses(sf: sessionmaker[Session], run_id: uuid.UUID) -> dict[str, str]:
    with sf() as session:
        rows = session.scalars(select(FindingRow).where(FindingRow.run_id == run_id))
        return {r.requirement_key: r.status.value for r in rows}


def _facts(sf: sessionmaker[Session], run_id: uuid.UUID) -> list[ExtractedFact]:
    with sf() as session:
        rows = list(session.scalars(select(ExtractedFact).where(ExtractedFact.run_id == run_id)))
        for row in rows:
            session.expunge(row)
        return rows


# ------------------------------------------------------------------ tests


def test_llm_mode_run_reproduces_the_labelled_findings(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    install_provider: Callable[[FakeProvider], None],
    llm_worker: Callable[[Settings], int],
) -> None:
    seeded = seed_case(session_factory, app_settings, confirmed_policy_id, "case_001")
    provider = FakeProvider(labelled_facts(seeded.labels))
    install_provider(provider)
    health = client.get("/health")
    assert health.json()["execution_mode"] == "llm"
    assert health.json()["llm_configured"] is True
    assert FAKE_KEY not in health.text

    run_id = _start(client, seeded.case_id)
    assert llm_worker(app_settings) == 1

    # One real request, in the shape the go-live configuration sends.
    assert provider.hits == 1
    body = provider.bodies[0]
    assert body["model"] == MODEL
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["output_config"]["effort"] == app_settings.llm_effort
    assert any(FAKE_KEY in v for v in provider.headers[0].values())  # key sent as configured
    assert "SYN-0001" not in json.dumps(body["system"])  # the system prompt is case-agnostic

    run = _run(session_factory, run_id)
    assert run.status is RunStatus.AWAITING_REVIEW, run.error_detail
    assert run.execution_mode.value == "llm"
    assert run.model_id == MODEL
    assert run.prompt_version == "extract_facts_v1"
    assert run.usage["input_tokens"] == USAGE["input_tokens"]
    assert run.usage["output_tokens"] == USAGE["output_tokens"]
    assert run.usage["llm_calls"] == 1

    facts = _facts(session_factory, run_id)
    assert len(facts) == len(labelled_facts(seeded.labels))
    assert all(f.validation_status is ValidationStatus.VALID for f in facts)

    statuses = _statuses(session_factory, run_id)
    assert {k: statuses[k] for k in seeded.labels["expected_findings"]} == seeded.labels[
        "expected_findings"
    ]

    calls = _events(session_factory, run_id, RunEventType.LLM_CALL)
    assert len(calls) == 1
    assert calls[0].detail["model_id"] == MODEL
    assert calls[0].detail["cache_hit"] is False
    assert calls[0].detail["usage"]["input_tokens"] == USAGE["input_tokens"]
    with session_factory() as session:
        job = session.scalar(select(WorkflowJob).where(WorkflowJob.run_id == run_id))
        assert job is not None
        assert job.status is JobStatus.SUCCEEDED


def test_llm_mode_with_the_replay_cache_pays_for_a_request_only_once(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    install_provider: Callable[[FakeProvider], None],
    llm_worker: Callable[[Settings], int],
) -> None:
    settings = app_settings.model_copy(update={"llm_cache_mode": "read_write"})
    seeded = seed_case(session_factory, settings, confirmed_policy_id, "case_001")
    provider = FakeProvider(labelled_facts(seeded.labels))
    install_provider(provider)

    first = _start(client, seeded.case_id)
    assert llm_worker(settings) == 1
    assert provider.hits == 1
    assert len(list(settings.llm_cache_dir.glob("*.json"))) == 1  # recorded

    # Same case, same documents (same segment markers): the request is identical.
    second = _start(client, seeded.case_id)
    assert llm_worker(settings) == 1
    assert provider.hits == 1  # no second transport call

    for run_id, hit in ((first, False), (second, True)):
        run = _run(session_factory, run_id)
        assert run.status is RunStatus.AWAITING_REVIEW, run.error_detail
        assert run.model_id == MODEL
        (event,) = _events(session_factory, run_id, RunEventType.LLM_CALL)
        assert event.detail["cache_hit"] is hit
    assert _statuses(session_factory, first) == _statuses(session_factory, second)


def test_a_non_fixture_document_works_in_llm_mode_but_not_in_demo_mode(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    install_provider: Callable[[FakeProvider], None],
    llm_worker: Callable[[Settings], int],
    test_url: str,
) -> None:
    with session_factory() as session:
        case = cases.create_case(
            session,
            cases.NewCase(
                synthetic_patient_ref="SYN-9001",
                procedure=Procedure.KNEE_MRI,
                laterality=CaseLaterality.LEFT,
                request_date=date(2026, 11, 20),
                selected_pathway=Pathway.NON_INJURY_PERSISTENT_PAIN,
                policy_version_id=uuid.UUID(confirmed_policy_id),
            ),
        )
        case_id = str(case.id)
    upload = client.post(
        f"/cases/{case_id}/documents",
        files=[("files", ("synthetic_note.txt", SYNTHETIC_NOTE.encode(), "text/plain"))],
    )
    assert upload.status_code in (200, 201), upload.text
    provider = FakeProvider(SYNTHETIC_FACTS)
    install_provider(provider)

    llm_run = _start(client, case_id)
    assert llm_worker(app_settings) == 1
    assert provider.hits == 1
    run = _run(session_factory, llm_run)
    assert run.status is RunStatus.AWAITING_REVIEW, run.error_detail
    facts = _facts(session_factory, llm_run)
    assert [f.validation_status for f in facts] == [ValidationStatus.VALID]
    assert _statuses(session_factory, llm_run)  # findings were computed

    # The same document in demo mode: rejected, because it is not a bundled sample.
    demo_run = _start(client, case_id)
    with checkpointer(checkpoint_url(test_url)) as saver:
        demo = DemoExtractor(app_settings.fixtures_dir)
        assert Worker(session_factory, app_settings, saver, demo).run_until_idle() == 1
    run = _run(session_factory, demo_run)
    assert run.status is RunStatus.FAILED
    assert run.error_code is RunErrorCode.DEMO_UNSUPPORTED


def test_a_provider_refusal_fails_the_llm_run_with_provider_refused(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    install_provider: Callable[[FakeProvider], None],
    llm_worker: Callable[[Settings], int],
) -> None:
    seeded = seed_case(session_factory, app_settings, confirmed_policy_id, "case_001")
    provider = FakeProvider([], refuse=True)
    install_provider(provider)

    run_id = _start(client, seeded.case_id)
    assert llm_worker(app_settings) == 1

    assert provider.hits == 1  # a refusal is deterministic: never retried
    run = _run(session_factory, run_id)
    assert run.status is RunStatus.FAILED
    assert run.error_code is RunErrorCode.PROVIDER_REFUSED
    errors = _events(session_factory, run_id, RunEventType.ERROR)
    assert any(e.detail.get("code") == "PROVIDER_REFUSED" for e in errors)
    assert not _facts(session_factory, run_id)


def test_llm_mode_without_credentials_stops_the_worker_with_a_clear_message(
    app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No key and no SDK credential chain: the worker refuses to start (never mid-run)."""

    def no_credentials(**kwargs: Any) -> anthropic.Anthropic:
        raise anthropic.CredentialsError("no credentials (simulated)")

    monkeypatch.setattr(anthropic, "Anthropic", no_credentials)
    settings = app_settings.model_copy(update={"anthropic_api_key": None})
    with pytest.raises(SystemExit) as stopped:
        make_extractor(settings)
    assert "ANTHROPIC_API_KEY" in str(stopped.value)
