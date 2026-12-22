"""M4 end to end: API -> job -> worker -> LangGraph -> validated facts -> findings.

Runs the real graph and checkpointer in-process with the demo extractor.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session, sessionmaker

from priorauth.config import Settings
from priorauth.db.models import AnalysisRun, ExtractedFact, FindingRow, RunEvent, WorkflowJob
from priorauth.domain.enums import JobStatus, RunStatus, ValidationStatus
from priorauth.llm.base import ExtractionRequest, ExtractionResult
from priorauth.llm.demo import DemoExtractor
from priorauth.worker.main import Worker, checkpointer
from tests.pipeline import checkpoint_url, run_worker, seed_case

pytestmark = pytest.mark.integration

CASE_KEYS = [f"case_00{i}" for i in range(1, 6)]


def _start(client: TestClient, case_id: str) -> str:
    response = client.post(f"/cases/{case_id}/runs", json={})
    assert response.status_code == 202, response.text
    run_id: str = response.json()["run_id"]
    return run_id


def _leaf_statuses(sf: sessionmaker[Session], run_id: str) -> dict[str, str]:
    with sf() as session:
        rows = session.scalars(select(FindingRow).where(FindingRow.run_id == uuid.UUID(run_id)))
        return {r.requirement_key: r.status.value for r in rows}


@pytest.mark.parametrize("case_key", CASE_KEYS)
def test_demo_run_reproduces_the_labelled_findings(
    case_key: str,
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    seeded = seed_case(session_factory, app_settings, confirmed_policy_id, case_key)
    run_id = _start(client, seeded.case_id)

    assert run_worker(session_factory, app_settings, test_url) == 1

    with session_factory() as session:
        run = session.get(AnalysisRun, uuid.UUID(run_id))
        assert run is not None
        assert run.status is RunStatus.AWAITING_REVIEW, run.error_detail
        facts = list(session.scalars(select(ExtractedFact).where(ExtractedFact.run_id == run.id)))
        job = session.scalar(select(WorkflowJob).where(WorkflowJob.run_id == run.id))
        assert job is not None
        assert job.status is JobStatus.SUCCEEDED
    assert facts
    assert all(f.validation_status is ValidationStatus.VALID for f in facts)
    assert len(facts) == sum(
        1
        for f in seeded.labels["facts"]
        if any(
            d["file"] == f["file"] and d["expected_outcome"] == "processed"
            for d in seeded.labels["documents"]
        )
    )

    statuses = _leaf_statuses(session_factory, run_id)
    for key, expected in seeded.labels["expected_findings"].items():
        assert statuses[key] == expected, f"{case_key} {key}"


def test_unreadable_document_turns_gaps_into_needs_review_with_disclosure(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    seeded = seed_case(session_factory, app_settings, confirmed_policy_id, "case_005")
    run_id = _start(client, seeded.case_id)
    run_worker(session_factory, app_settings, test_url)

    with session_factory() as session:
        run = session.get(AnalysisRun, uuid.UUID(run_id))
        assert run is not None
        unreadable = run.completeness["unreadable_documents"]
        assert [u["filename"] for u in unreadable] == ["03_xray_report_scan.pdf"]
        assert unreadable[0]["error_code"] == "FILE_IMAGE_ONLY"
        ni4 = session.scalar(
            select(FindingRow).where(
                FindingRow.run_id == run.id, FindingRow.requirement_key == "NI.4"
            )
        )
        assert ni4 is not None
        assert ni4.status.value == "needs_review"
        assert "03_xray_report_scan.pdf" in ni4.explanation
        assert ni4.calculation_details["coverage"]["status_changed"] is True


class _CrossCaseExtractor:
    """Demo facts, plus one fact that cites a segment marker from another case."""

    def __init__(self, inner: DemoExtractor, foreign_marker: str) -> None:
        self.inner = inner
        self.foreign_marker = foreign_marker
        self.attempts: list[int] = []

    def extract(self, request: ExtractionRequest) -> ExtractionResult:
        self.attempts.append(request.attempt)
        result = self.inner.extract(request)
        if request.attempt > 0:
            return result
        forged = result.facts[0].model_copy(update={"segment_id": self.foreign_marker})
        return ExtractionResult(
            facts=(*result.facts, forged),
            call_key=result.call_key,
            model_id=result.model_id,
            prompt_version=result.prompt_version,
            usage=result.usage,
        )


def test_cross_case_citation_is_rejected_and_retried_once(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    from priorauth.llm.base import segment_marker
    from priorauth.services import runs

    other = seed_case(session_factory, app_settings, confirmed_policy_id, "case_002")
    seeded = seed_case(session_factory, app_settings, confirmed_policy_id, "case_001")
    with session_factory() as session:
        foreign_segment = session.execute(
            text(
                "SELECT s.id FROM document_segments s JOIN documents d ON d.id = s.document_id "
                "WHERE d.case_id = :case LIMIT 1"
            ),
            {"case": other.case_id},
        ).scalar_one()
    run_id = _start(client, seeded.case_id)

    extractor = _CrossCaseExtractor(
        DemoExtractor(app_settings.fixtures_dir), segment_marker(foreign_segment)
    )
    with checkpointer(checkpoint_url(test_url)) as saver:
        Worker(session_factory, app_settings, saver, extractor).run_until_idle()

    assert extractor.attempts == [0, 1]  # one re-extraction with feedback, then stop
    with session_factory() as session:
        forged = session.scalar(
            select(ExtractedFact).where(
                ExtractedFact.run_id == uuid.UUID(run_id),
                ExtractedFact.validation_status == ValidationStatus.INVALID_REFERENCE,
            )
        )
        assert forged is not None
        assert forged.document_id is None
        assert forged.ref is None
        run = runs.get_run(session, uuid.UUID(run_id))
        assert run.status is RunStatus.AWAITING_REVIEW
        assert run.completeness["facts_invalid"] == 1
        # The forged fact supports nothing.
        statuses = _leaf_statuses(session_factory, run_id)
    assert statuses["NI.1"] == "supported"
    for key, expected in seeded.labels["expected_findings"].items():
        assert statuses[key] == expected


class _CrashingExtractor:
    """Simulates the worker process dying mid-extraction (not an ordinary exception)."""

    def __init__(self, inner: DemoExtractor) -> None:
        self.inner = inner
        self.calls = 0

    def extract(self, request: ExtractionRequest) -> ExtractionResult:
        self.calls += 1
        if self.calls == 1:
            raise KeyboardInterrupt  # BaseException: escapes the worker like a crash would
        return self.inner.extract(request)


def test_crashed_worker_is_recovered_from_the_checkpoint(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    seeded = seed_case(session_factory, app_settings, confirmed_policy_id, "case_001")
    run_id = _start(client, seeded.case_id)
    extractor = _CrashingExtractor(DemoExtractor(app_settings.fixtures_dir))

    with checkpointer(checkpoint_url(test_url)) as saver:
        with pytest.raises(KeyboardInterrupt):
            Worker(session_factory, app_settings, saver, extractor, owner="w1").run_once()

        # The lease expires; a second worker re-claims the same job.
        with session_factory.begin() as session:
            session.execute(
                update(WorkflowJob)
                .where(WorkflowJob.run_id == uuid.UUID(run_id))
                .values(lease_expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )
        Worker(session_factory, app_settings, saver, extractor, owner="w2").run_until_idle()

    with session_factory() as session:
        run = session.get(AnalysisRun, uuid.UUID(run_id))
        assert run is not None
        assert run.status is RunStatus.AWAITING_REVIEW
        job = session.scalar(select(WorkflowJob).where(WorkflowJob.run_id == run.id))
        assert job is not None
        assert job.status is JobStatus.SUCCEEDED
        assert job.attempts == 2
        starts: dict[str, int] = {}
        for event in session.scalars(
            select(RunEvent).where(
                RunEvent.run_id == run.id, RunEvent.event_type == "stage_started"
            )
        ):
            starts[event.stage or ""] = starts.get(event.stage or "", 0) + 1
    # Finished nodes are not re-run; only the interrupted one runs again.
    assert starts["validate_case"] == 1
    assert starts["extract_documents"] == 1
    assert starts["extract_facts"] == 2
    statuses = _leaf_statuses(session_factory, run_id)
    for key, expected in seeded.labels["expected_findings"].items():
        assert statuses[key] == expected
