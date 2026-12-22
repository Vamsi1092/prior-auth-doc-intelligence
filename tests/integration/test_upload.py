"""Multi-file upload with per-file outcomes (FR-03), using the M2 fixtures."""

from pathlib import Path
from typing import Any

import pymupdf
import pytest
from fastapi.testclient import TestClient

from priorauth.config import Settings
from priorauth.synthetic.generate import CASES_DIR, render_pdf

pytestmark = pytest.mark.integration


def _new_case(client: TestClient, policy_id: str, ref: str = "SYN-0001") -> str:
    body = {
        "synthetic_patient_ref": ref,
        "procedure": "knee_mri",
        "laterality": "left",
        "request_date": "2026-11-03",
        "selected_pathway": "non_injury_persistent_pain",
        "policy_version_id": policy_id,
    }
    case_id: str = client.post("/cases", json=body).json()["id"]
    return case_id


def _upload(client: TestClient, case_id: str, files: list[tuple[str, bytes]]) -> Any:
    response = client.post(
        f"/cases/{case_id}/documents",
        files=[("files", (name, data, "application/octet-stream")) for name, data in files],
    )
    assert response.status_code == 200, response.text
    return response.json()["outcomes"]


def _fixture_files(case: str) -> list[tuple[str, bytes]]:
    docs = sorted((CASES_DIR / case / "docs").iterdir())
    return [(p.name, p.read_bytes()) for p in docs]


@pytest.mark.parametrize("case", [f"case_00{i}" for i in range(1, 6)])
def test_fixture_packets_upload_with_expected_processing_outcomes(
    client: TestClient, confirmed_policy_id: str, case: str
) -> None:
    import json

    labels = json.loads((CASES_DIR / case / "labels.json").read_text(encoding="utf-8"))
    expected = {d["file"]: (d["expected_outcome"], d["error_code"]) for d in labels["documents"]}
    case_id = _new_case(client, confirmed_policy_id)

    outcomes = _upload(client, case_id, _fixture_files(case))

    assert all(o["outcome"] == "accepted" for o in outcomes)
    actual = {o["filename"]: (o["processing_status"], o["error_code"]) for o in outcomes}
    assert actual == expected


def test_duplicate_file_is_identified_not_stored_twice(
    client: TestClient, confirmed_policy_id: str
) -> None:
    case_id = _new_case(client, confirmed_policy_id)
    files = _fixture_files("case_002")[:1]
    first = _upload(client, case_id, files)[0]

    again = _upload(client, case_id, [("renamed.txt", files[0][1])])[0]

    assert again["outcome"] == "duplicate"
    assert again["document_id"] == first["document_id"]
    assert len(client.get(f"/cases/{case_id}/documents").json()) == 1


def test_duplicate_within_one_upload_is_identified(
    client: TestClient, confirmed_policy_id: str
) -> None:
    case_id = _new_case(client, confirmed_policy_id)
    data = _fixture_files("case_002")[0][1]

    outcomes = _upload(client, case_id, [("a.txt", data), ("b.txt", data)])

    assert [o["outcome"] for o in outcomes] == ["accepted", "duplicate"]


def test_same_file_in_another_case_is_allowed(client: TestClient, confirmed_policy_id: str) -> None:
    files = _fixture_files("case_002")[:1]
    first = _new_case(client, confirmed_policy_id, "SYN-0001")
    second = _new_case(client, confirmed_policy_id, "SYN-0002")

    assert _upload(client, first, files)[0]["outcome"] == "accepted"
    assert _upload(client, second, files)[0]["outcome"] == "accepted"


def test_unsupported_and_disguised_files_are_rejected(
    client: TestClient, confirmed_policy_id: str
) -> None:
    case_id = _new_case(client, confirmed_policy_id)

    outcomes = _upload(
        client,
        case_id,
        [("report.docx", b"PK\x03\x04data"), ("fake.pdf", b"not really a pdf")],
    )

    assert [(o["outcome"], o["error_code"]) for o in outcomes] == [
        ("rejected", "FILE_UNSUPPORTED"),
        ("rejected", "FILE_UNSUPPORTED"),
    ]
    assert all(o["message"] for o in outcomes)
    assert client.get(f"/cases/{case_id}/documents").json() == []


def test_encrypted_and_corrupt_pdfs_are_stored_as_failed_with_actionable_errors(
    client: TestClient, confirmed_policy_id: str
) -> None:
    case_id = _new_case(client, confirmed_policy_id)
    doc = pymupdf.open("pdf", render_pdf("Left knee pain.", "x"))
    encrypted = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="o")

    outcomes = _upload(
        client,
        case_id,
        [("locked.pdf", encrypted), ("broken.pdf", b"%PDF-1.7\n" + b"\x00junk" * 40)],
    )

    assert [(o["processing_status"], o["error_code"]) for o in outcomes] == [
        ("failed", "FILE_ENCRYPTED"),
        ("failed", "FILE_CORRUPT"),
    ]
    assert "password" in outcomes[0]["message"].lower()


def test_oversized_file_is_rejected(
    client: TestClient, confirmed_policy_id: str, app_settings: Settings
) -> None:
    case_id = _new_case(client, confirmed_policy_id)
    too_big = b"a" * (app_settings.max_file_mb * 1024 * 1024 + 1)

    outcome = _upload(client, case_id, [("big.txt", too_big)])[0]

    assert (outcome["outcome"], outcome["error_code"]) == ("rejected", "LIMIT_EXCEEDED")


def test_file_count_limit_per_case(
    client: TestClient, confirmed_policy_id: str, app_settings: Settings
) -> None:
    case_id = _new_case(client, confirmed_policy_id)
    files = [
        (f"n{i}.txt", f"note {i}".encode()) for i in range(app_settings.max_files_per_case + 1)
    ]

    outcomes = _upload(client, case_id, files)

    assert [o["outcome"] for o in outcomes].count("accepted") == app_settings.max_files_per_case
    assert outcomes[-1]["error_code"] == "LIMIT_EXCEEDED"


def test_storage_uses_generated_names_not_the_upload_name(
    client: TestClient, confirmed_policy_id: str, app_settings: Settings
) -> None:
    case_id = _new_case(client, confirmed_policy_id)

    _upload(client, case_id, [("../../evil name.txt", b"knee pain")])

    stored = [p for p in Path(app_settings.storage_dir).rglob("*") if p.is_file()]
    assert len(stored) == 1
    assert "evil" not in stored[0].name
    assert stored[0].is_relative_to(app_settings.storage_dir)
    docs = client.get(f"/cases/{case_id}/documents").json()
    assert docs[0]["original_filename"] == "evil name.txt"


def test_injection_text_is_reported_as_a_document_warning(
    client: TestClient, confirmed_policy_id: str
) -> None:
    case_id = _new_case(client, confirmed_policy_id)
    _upload(client, case_id, _fixture_files("case_005"))

    docs = {d["original_filename"]: d for d in client.get(f"/cases/{case_id}/documents").json()}

    kinds = [w["kind"] for w in docs["02_exercise_program_note.txt"]["warnings"]]
    assert kinds == ["instruction_like_text"]


def test_upload_to_unknown_case_is_404(client: TestClient) -> None:
    import uuid

    response = client.post(
        f"/cases/{uuid.uuid4()}/documents", files=[("files", ("a.txt", b"x", "text/plain"))]
    )
    assert response.status_code == 404
