"""Run API and JSON report (plan §7 M4; FR-12, FR-23, FR-26, FR-28)."""

import hashlib
import json
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from priorauth.config import Settings
from tests.pipeline import CASES_DIR, run_worker, seed_case

pytestmark = pytest.mark.integration

PIPELINE_STAGES = [
    "validate_case",
    "extract_documents",
    "extract_facts",
    "validate_evidence",
    "evaluate_requirements",
    "persist_findings",
]

EXTRA_DOC = CASES_DIR / "case_002" / "docs" / "01_office_visit.txt"

FR26_KEYS = {
    "report_format_version",
    "disclaimer",
    "case",
    "policy",
    "run",
    "inputs",
    "completeness",
    "facts",
    "original_findings",
    "reviewed_findings",
    "review_cutoff_seq",
    "open_items",
    "clarification_questions",
    "content_sha256",
}


def _seed(session_factory: sessionmaker[Session], settings: Settings, policy_id: str) -> str:
    return seed_case(session_factory, settings, policy_id, case_key="case_001").case_id


def _start(client: TestClient, case_id: str, key: str | None = None) -> dict[str, Any]:
    body = {"idempotency_key": key} if key else None
    response = client.post(f"/cases/{case_id}/runs", json=body)
    assert response.status_code == 202, response.text
    data: dict[str, Any] = response.json()
    return data


def _completed_run(
    client: TestClient,
    session_factory: sessionmaker[Session],
    settings: Settings,
    test_url: str,
    policy_id: str,
) -> tuple[str, str]:
    case_id = _seed(session_factory, settings, policy_id)
    run_id = _start(client, case_id)["run_id"]
    assert run_worker(session_factory, settings, test_url) >= 1
    return case_id, run_id


def test_start_run_and_worker_reaches_awaiting_review(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    case_id = _seed(session_factory, app_settings, confirmed_policy_id)

    started = _start(client, case_id)
    assert started["status"] == "queued"
    assert started["created"] is True
    assert uuid.UUID(started["job_id"])

    run_worker(session_factory, app_settings, test_url)
    detail = client.get(f"/runs/{started['run_id']}")

    assert detail.status_code == 200
    run = detail.json()
    assert run["status"] == "awaiting_review"
    assert run["review_status"] == "unreviewed"
    seen = {(e["stage"], e["event_type"]) for e in run["stages"]}
    for stage in PIPELINE_STAGES:
        assert (stage, "stage_started") in seen, stage
        assert (stage, "stage_completed") in seen, stage
    ids = [e["id"] for e in run["stages"]]
    assert ids == sorted(ids)
    assert run["manifest"]
    assert all(len(d["sha256"]) == 64 for d in run["manifest"])
    assert any(f["validation_status"] == "valid" for f in run["facts"])
    assert run["findings"]
    cited = [e for f in run["findings"] for e in f["evidence"]]
    assert cited
    assert all(e["quote"] and e["filename"] for e in cited)


def test_same_idempotency_key_returns_same_run(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
) -> None:
    case_id = _seed(session_factory, app_settings, confirmed_policy_id)

    first = _start(client, case_id, key="start-1")
    again = _start(client, case_id, key="start-1")

    assert again["run_id"] == first["run_id"]
    assert again["job_id"] == first["job_id"]
    assert again["created"] is False


def test_second_start_while_first_is_queued_is_409_run_conflict(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
) -> None:
    case_id = _seed(session_factory, app_settings, confirmed_policy_id)
    _start(client, case_id, key="start-1")

    conflict = client.post(f"/cases/{case_id}/runs", json={"idempotency_key": "start-2"})

    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "run_conflict"


def test_evaluate_requirements_records_stage_completed(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    _, run_id = _completed_run(client, session_factory, app_settings, test_url, confirmed_policy_id)

    events = client.get(f"/runs/{run_id}").json()["stages"]

    assert ("evaluate_requirements", "stage_completed") in {
        (e["stage"], e["event_type"]) for e in events
    }


def test_unknown_case_and_unknown_run_are_404(client: TestClient) -> None:
    missing = uuid.uuid4()

    assert client.post(f"/cases/{missing}/runs").status_code == 404
    assert client.get(f"/cases/{missing}/runs").status_code == 404
    assert client.get(f"/runs/{missing}").status_code == 404
    assert client.get(f"/runs/{missing}/report").status_code == 404


def test_case_without_documents_is_422(client: TestClient, confirmed_policy_id: str) -> None:
    created = client.post(
        "/cases",
        json={
            "synthetic_patient_ref": "SYN-0099",
            "procedure": "knee_mri",
            "laterality": "left",
            "request_date": "2026-11-03",
            "selected_pathway": "non_injury_persistent_pain",
            "policy_version_id": confirmed_policy_id,
        },
    )
    assert created.status_code == 201

    response = client.post(f"/cases/{created.json()['id']}/runs")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_overlong_idempotency_key_is_422(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
) -> None:
    case_id = _seed(session_factory, app_settings, confirmed_policy_id)

    response = client.post(f"/cases/{case_id}/runs", json={"idempotency_key": "k" * 101})

    assert response.status_code == 422


def test_list_runs_for_case(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
) -> None:
    case_id = _seed(session_factory, app_settings, confirmed_policy_id)
    run_id = _start(client, case_id)["run_id"]

    response = client.get(f"/cases/{case_id}/runs")

    assert response.status_code == 200
    items = response.json()
    assert [r["id"] for r in items] == [run_id]
    assert items[0]["status"] == "queued"
    assert items[0]["execution_mode"] in {"demo", "llm"}


def test_report_has_fr26_fields_a_verifiable_hash_and_is_deterministic(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    _, run_id = _completed_run(client, session_factory, app_settings, test_url, confirmed_policy_id)

    first = client.get(f"/runs/{run_id}/report")
    second = client.get(f"/runs/{run_id}/report")

    assert first.status_code == 200
    assert first.content == second.content
    report = first.json()
    assert report.keys() >= FR26_KEYS
    body = {k: v for k, v in report.items() if k != "content_sha256"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert report["content_sha256"] == hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert report["case"]["synthetic_patient_ref"].startswith("SYN-")
    assert report["policy"]["config_hash"]
    assert report["run"]["id"] == run_id
    assert report["run"]["pipeline_version"]
    assert report["inputs"]
    assert all(len(d["sha256"]) == 64 for d in report["inputs"])
    assert {"unreadable_documents", "facts_invalid"} <= report["completeness"].keys()
    # Awaiting review, nobody has acted: a live draft in which nothing is reviewed yet.
    assert report["report_kind"] == "draft"
    assert report["review_cutoff_seq"] == 0
    assert report["review_status"] == "unreviewed"
    assert report["review_actions"] == []
    assert {f["review_marker"] for f in report["reviewed_findings"]} == {"not_reviewed"}
    assert [f["effective_status"] for f in report["reviewed_findings"]] == [
        f["status"] for f in report["original_findings"]
    ]
    assert report["original_findings"]
    refs = {f["ref"] for f in report["facts"] if f["ref"]}
    cited = {e["ref"] for f in report["original_findings"] for e in f["evidence"]}
    assert cited
    assert cited <= refs
    for question in report["clarification_questions"]:
        assert question["requirement_key"]
        assert question["question"]


def test_new_run_after_awaiting_review_has_new_manifest_and_old_findings_unchanged(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    case_id, first_id = _completed_run(
        client, session_factory, app_settings, test_url, confirmed_policy_id
    )
    before = client.get(f"/runs/{first_id}").json()
    upload = client.post(
        f"/cases/{case_id}/documents",
        # Demo mode only knows fixture bytes, so the "new evidence" is another fixture file.
        files=[("files", ("99_extra_note.txt", EXTRA_DOC.read_bytes(), "text/plain"))],
    )
    assert upload.status_code == 200

    second_id = _start(client, case_id)["run_id"]
    run_worker(session_factory, app_settings, test_url)

    after = client.get(f"/runs/{first_id}").json()
    second = client.get(f"/runs/{second_id}").json()
    assert second_id != first_id
    assert second["status"] == "awaiting_review"
    assert len(second["manifest"]) == len(before["manifest"]) + 1
    assert after["manifest"] == before["manifest"]
    assert after["findings"] == before["findings"]
    assert after["facts"] == before["facts"]
    listed = [r["id"] for r in client.get(f"/cases/{case_id}/runs").json()]
    assert listed == [second_id, first_id]
