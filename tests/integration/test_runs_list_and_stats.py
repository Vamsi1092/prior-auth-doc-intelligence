"""GET /runs, GET /stats and the additive /health llm_model field."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from priorauth.config import Settings
from priorauth.db.session import make_engine
from tests.conftest import ClientFactory
from tests.pipeline import labels_for, run_worker, seed_case

pytestmark = pytest.mark.integration


def _two_cases(
    client: TestClient,
    session_factory: sessionmaker[Session],
    settings: Settings,
    policy_id: str,
    test_url: str,
) -> tuple[str, str, str]:
    """case_001 has a run awaiting review; case_002 has a queued run."""
    first = seed_case(session_factory, settings, policy_id, "case_001").case_id
    run_a = client.post(f"/cases/{first}/runs").json()["run_id"]
    run_worker(session_factory, settings, test_url)
    second = seed_case(session_factory, settings, policy_id, "case_002").case_id
    assert client.post(f"/cases/{second}/runs").status_code == 202
    return first, second, run_a


def test_runs_list_is_newest_first_with_case_ref_and_paging(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    first, second, run_a = _two_cases(
        client, session_factory, app_settings, confirmed_policy_id, test_url
    )

    body = client.get("/runs").json()

    assert body["total"] == 2
    assert body["limit"] == 25
    assert body["offset"] == 0
    assert [i["case_id"] for i in body["items"]] == [second, first]
    item = body["items"][1]
    assert item["id"] == run_a
    assert item["synthetic_patient_ref"] == labels_for("case_001")["case"]["patient_ref"]
    assert item["status"] == "awaiting_review"
    for key in (
        "review_status",
        "stage",
        "execution_mode",
        "model_id",
        "error_code",
        "created_at",
        "started_at",
        "completed_at",
    ):
        assert key in item

    page = client.get("/runs", params={"limit": 1, "offset": 1}).json()
    assert page["total"] == 2
    assert [i["id"] for i in page["items"]] == [run_a]


def test_runs_list_filters(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    first, _second, run_a = _two_cases(
        client, session_factory, app_settings, confirmed_policy_id, test_url
    )

    by_status = client.get("/runs", params={"status": "awaiting_review"}).json()
    assert [i["id"] for i in by_status["items"]] == [run_a]
    assert by_status["total"] == 1

    by_review = client.get("/runs", params={"review_status": "reviewed"}).json()
    assert by_review == {"items": [], "total": 0, "limit": 25, "offset": 0}

    by_case = client.get("/runs", params={"case_id": first}).json()
    assert [i["id"] for i in by_case["items"]] == [run_a]

    assert client.get("/runs", params={"status": "bogus"}).status_code == 422
    assert client.get("/runs", params={"limit": 0}).status_code == 422


def test_stats_counts_every_status(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    empty = client.get("/stats").json()
    assert empty["cases_total"] == 0
    assert empty["runs_total"] == 0
    assert empty["runs_by_status"]["queued"] == 0

    _two_cases(client, session_factory, app_settings, confirmed_policy_id, test_url)
    seed_case(session_factory, app_settings, confirmed_policy_id, "case_003")

    stats = client.get("/stats").json()

    assert stats["cases_total"] == 3
    assert stats["runs_total"] == 2
    assert stats["runs_by_status"]["awaiting_review"] == 1
    assert stats["runs_by_status"]["queued"] == 1
    assert stats["latest_run_by_status"]["awaiting_review"] == 1
    assert stats["latest_run_by_status"]["queued"] == 1
    assert stats["latest_run_by_review_status"]["unreviewed"] == 2
    assert stats["cases_without_runs"] == 1
    assert stats["open_review_count"] == 1
    assert set(stats["runs_by_status"]) == {
        "queued",
        "running",
        "awaiting_review",
        "finalizing",
        "completed",
        "failed",
        "cancelled",
    }


def test_health_exposes_model_only_in_llm_mode(
    client_for: ClientFactory, settings: Settings
) -> None:
    engine = make_engine(settings.test_database_url.get_secret_value())
    demo = client_for(engine).get("/health").json()
    assert "llm_model" in demo
    if settings.execution_mode == "demo":
        assert demo["llm_model"] is None
    else:
        assert demo["llm_model"] == settings.llm_model
