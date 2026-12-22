import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def _case(policy_id: str, **overrides: Any) -> dict[str, Any]:
    body = {
        "synthetic_patient_ref": "SYN-0001",
        "procedure": "knee_mri",
        "laterality": "left",
        "request_date": "2026-11-03",
        "selected_pathway": "non_injury_persistent_pain",
        "policy_version_id": policy_id,
    }
    return body | overrides


def test_create_case_returns_id_and_supported_scope(
    client: TestClient, confirmed_policy_id: str
) -> None:
    response = client.post("/cases", json=_case(confirmed_policy_id))

    assert response.status_code == 201
    body = response.json()
    assert uuid.UUID(body["id"])
    assert body["scope_status"] == "supported"


def test_unsupported_pathway_is_flagged(client: TestClient, confirmed_policy_id: str) -> None:
    response = client.post(
        "/cases", json=_case(confirmed_policy_id, selected_pathway="acute_injury")
    )
    assert response.status_code == 201
    assert response.json()["scope_status"] == "unsupported"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("synthetic_patient_ref", "MRN-12345"),
        ("synthetic_patient_ref", "SYN-ab"),
        ("laterality", "unknown"),
        ("procedure", "hip_mri"),
        ("selected_pathway", "vibes"),
        ("request_date", "next tuesday"),
    ],
)
def test_invalid_fields_are_rejected(
    client: TestClient, confirmed_policy_id: str, field: str, value: str
) -> None:
    response = client.post("/cases", json=_case(confirmed_policy_id, **{field: value}))
    assert response.status_code == 422


def test_missing_field_is_rejected(client: TestClient, confirmed_policy_id: str) -> None:
    body = _case(confirmed_policy_id)
    del body["laterality"]
    assert client.post("/cases", json=body).status_code == 422


def test_unknown_policy_version_is_rejected(client: TestClient) -> None:
    response = client.post("/cases", json=_case(str(uuid.uuid4())))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_list_cases_is_paginated_with_total(client: TestClient, confirmed_policy_id: str) -> None:
    for i in range(3):
        client.post("/cases", json=_case(confirmed_policy_id, synthetic_patient_ref=f"SYN-00{i}9"))

    page = client.get("/cases", params={"limit": 2, "offset": 0}).json()

    assert page["total"] == 3
    assert len(page["items"]) == 2
    assert client.get("/cases", params={"limit": 2, "offset": 2}).json()["items"].__len__() == 1


def test_get_case_includes_policy_version_and_document_counts(
    client: TestClient, confirmed_policy_id: str
) -> None:
    case_id = client.post("/cases", json=_case(confirmed_policy_id)).json()["id"]

    body = client.get(f"/cases/{case_id}").json()

    assert body["policy_version"]["policy_number"] == "DHP-RAD-014"
    assert body["policy_version"]["review_status"] == "confirmed"
    assert body["document_counts"] == {"total": 0, "processed": 0, "failed": 0}


def test_get_unknown_case_is_404(client: TestClient) -> None:
    response = client.get(f"/cases/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_list_cases_includes_document_counts_and_latest_run(
    client: TestClient, confirmed_policy_id: str
) -> None:
    case_id = client.post("/cases", json=_case(confirmed_policy_id)).json()["id"]

    item = client.get("/cases").json()["items"][0]

    assert item["id"] == case_id
    assert item["document_counts"] == {"total": 0, "processed": 0, "failed": 0}
    assert item["latest_run"] is None
