"""`GET /documents/{id}/segments`: source text with stable locations (FR-04)."""

import json
import uuid

import pytest
from fastapi.testclient import TestClient

from priorauth.domain.canonical import canonicalize
from priorauth.synthetic.generate import CASES_DIR

pytestmark = pytest.mark.integration


def _upload_case(client: TestClient, policy_id: str, case: str) -> dict[str, str]:
    body = {
        "synthetic_patient_ref": "SYN-0001",
        "procedure": "knee_mri",
        "laterality": "left",
        "request_date": "2026-11-03",
        "selected_pathway": "non_injury_persistent_pain",
        "policy_version_id": policy_id,
    }
    case_id = client.post("/cases", json=body).json()["id"]
    docs = sorted((CASES_DIR / case / "docs").iterdir())
    outcomes = client.post(
        f"/cases/{case_id}/documents",
        files=[("files", (p.name, p.read_bytes(), "application/octet-stream")) for p in docs],
    ).json()["outcomes"]
    return {o["filename"]: o["document_id"] for o in outcomes}


def test_pdf_segments_carry_page_numbers_and_offsets(
    client: TestClient, confirmed_policy_id: str
) -> None:
    ids = _upload_case(client, confirmed_policy_id, "case_001")

    body = client.get(f"/documents/{ids['02_pt_discharge.pdf']}/segments").json()

    assert body["document"]["page_count"] >= 1
    segments = body["segments"]
    assert segments[0]["page_number"] == 1
    joined = " ".join(s["text"] for s in segments)
    for s in segments:
        assert joined[s["doc_char_start"] : s["doc_char_end"]] == s["text"]


def test_every_labelled_quote_is_found_in_a_segment_of_its_document(
    client: TestClient, confirmed_policy_id: str
) -> None:
    """Demo mode (M4) relies on this: each fixture fact can cite a real stored segment."""
    for case in [f"case_00{i}" for i in range(1, 6)]:
        ids = _upload_case(client, confirmed_policy_id, case)
        labels = json.loads((CASES_DIR / case / "labels.json").read_text(encoding="utf-8"))
        for fact in labels["facts"]:
            segments = client.get(f"/documents/{ids[fact['file']]}/segments").json()["segments"]
            assert any(canonicalize(fact["quote"]) in s["text"] for s in segments), fact


def test_segment_ids_are_stable_across_reads(client: TestClient, confirmed_policy_id: str) -> None:
    ids = _upload_case(client, confirmed_policy_id, "case_002")
    url = f"/documents/{ids['01_office_visit.txt']}/segments"

    assert client.get(url).json() == client.get(url).json()


def test_failed_document_has_no_segments_but_reports_its_error(
    client: TestClient, confirmed_policy_id: str
) -> None:
    ids = _upload_case(client, confirmed_policy_id, "case_005")

    body = client.get(f"/documents/{ids['03_xray_report_scan.pdf']}/segments").json()

    assert body["segments"] == []
    assert body["document"]["processing_status"] == "failed"
    assert body["document"]["error_code"] == "FILE_IMAGE_ONLY"


def test_unknown_document_is_404(client: TestClient) -> None:
    assert client.get(f"/documents/{uuid.uuid4()}/segments").status_code == 404
