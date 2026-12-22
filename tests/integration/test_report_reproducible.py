"""Reviewed reports: snapshots, open items, HTML, reproducibility (FR-25, FR-26, FR-27)."""

import hashlib
import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from priorauth.config import Settings
from priorauth.db.models import ReportSnapshot
from priorauth.domain.enums import ReportFormat, ReportKind
from priorauth.reports import render
from priorauth.services import reports
from priorauth.storage import LocalStorage
from tests.pipeline import run_worker
from tests.review_helpers import finding_ids, paused_run, resume, review, run_status

pytestmark = pytest.mark.integration


def _snapshots(sf: sessionmaker[Session], run_id: str) -> list[ReportSnapshot]:
    with sf() as session:
        return list(
            session.scalars(
                select(ReportSnapshot)
                .where(ReportSnapshot.run_id == uuid.UUID(run_id))
                .order_by(ReportSnapshot.kind, ReportSnapshot.format)
            )
        )


@pytest.fixture
def finalized(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> tuple[str, dict[str, str], int]:
    """case_002 reviewed: NI.3 overridden to supported, NI.2 left insufficient, NI.5 follow-up."""
    _, run_id = paused_run(client, session_factory, app_settings, test_url, confirmed_policy_id)
    ids = finding_ids(session_factory, run_id)
    review(client, ids["NI.1"], "confirm")
    review(
        client,
        ids["NI.3"],
        "override",
        new_status="supported",
        reason="Imaging <b>report</b> attached to the referral & fax.",
    )
    last = review(client, ids["NI.5"], "follow_up", reason="Confirm the side with the clinic.")
    resume(client, run_id)
    assert run_worker(session_factory, app_settings, test_url) == 1
    assert run_status(session_factory, run_id) == "completed"
    return run_id, ids, int(last["seq"])


def test_finalize_stores_original_and_reviewed_snapshots_with_open_items(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    finalized: tuple[str, dict[str, str], int],
) -> None:
    run_id, _, cutoff = finalized
    snaps = _snapshots(session_factory, run_id)
    assert {(s.kind.value, s.format.value, s.review_cutoff_seq) for s in snaps} == {
        ("original", "json", 0),
        ("original", "html", 0),
        ("reviewed", "json", cutoff),
        ("reviewed", "html", cutoff),
    }
    storage = LocalStorage(app_settings.storage_dir)
    for snap in snaps:
        data = storage.get(snap.storage_key)
        assert hashlib.sha256(data).hexdigest() == snap.content_hash
        assert snap.content_hash in snap.storage_key
        assert snap.pipeline_version == "2"

    listed = client.get(f"/runs/{run_id}/reports").json()
    assert len(listed) == 4

    report = client.get(f"/runs/{run_id}/report").json()  # default: the reviewed snapshot
    assert report["report_kind"] == "reviewed"
    assert report["review_cutoff_seq"] == cutoff
    assert report["review_status"] == "reviewed_with_open_items"
    open_keys = {item["requirement_key"] for item in report["open_items"]}
    assert {"NI.2", "NI.5"} <= open_keys  # insufficient, and an open follow-up
    assert "NI.3" not in open_keys  # overridden to supported
    reviewed = {f["requirement_key"]: f for f in report["reviewed_findings"]}
    assert reviewed["NI.3"]["original_status"] == "not_found"
    assert reviewed["NI.3"]["effective_status"] == "supported"
    assert reviewed["NI.3"]["latest_action"]["reason"].startswith("Imaging")
    assert reviewed["NI.4"]["review_marker"] == "not_reviewed"
    assert {f["requirement_key"]: f["status"] for f in report["original_findings"]}[
        "NI.3"
    ] == "not_found"  # the original finding is still reported as the machine made it
    assert "authorization" in report["disclaimer"]
    assert "does not imply payer acceptance" in report["review_note"]

    run = client.get(f"/runs/{run_id}").json()
    assert run["status"] == "completed"
    assert run["review_status"] == "reviewed_with_open_items"

    original = client.get(f"/runs/{run_id}/report", params={"kind": "original"}).json()
    assert original["report_kind"] == "original"
    assert original["reviewed_findings"] is None
    assert original["review_cutoff_seq"] == 0


def test_html_report_is_print_friendly_escaped_and_shows_unresolved_items(
    client: TestClient, finalized: tuple[str, dict[str, str], int]
) -> None:
    run_id, _, _ = finalized
    response = client.get(f"/runs/{run_id}/report", params={"format": "html"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    html = response.text
    assert "@media print" in html
    assert "Unresolved items" in html
    assert "Not an authorization decision" in html
    assert "&lt;b&gt;report&lt;/b&gt;" in html  # reviewer text is escaped (autoescape on)
    assert "<b>report</b>" not in html
    assert "\u2714 Supported" in html  # icon plus text, never colour alone
    assert "Overridden" in html
    assert "SYN-" in html


def test_regenerating_at_the_recorded_cutoff_reproduces_the_hash_after_later_actions(
    client: TestClient,
    session_factory: sessionmaker[Session],
    finalized: tuple[str, dict[str, str], int],
) -> None:
    run_id, ids, cutoff = finalized
    stored = {(s.kind, s.format): s for s in _snapshots(session_factory, run_id)}

    # A later action (the API refuses actions on a completed run, so insert one directly:
    # the table is append-only, inserts are allowed) must not change the earlier report.
    with session_factory.begin() as session:
        session.execute(
            text(
                "INSERT INTO review_actions (id, run_id, finding_id, reviewer_ref, action, "
                "new_status, reason, event_key) VALUES (:id, :run, :finding, 'late', "
                "'override', 'supported', 'late decision', 'late-1')"
            ),
            {"id": uuid.uuid4(), "run": run_id, "finding": ids["NI.2"]},
        )

    with session_factory() as session:
        for kind, at in ((ReportKind.REVIEWED, cutoff), (ReportKind.ORIGINAL, 0)):
            for item in reports.render_reports(session, uuid.UUID(run_id), kind, at):
                assert item.content_hash == stored[(kind, item.format)].content_hash, (kind, item)
        # The live view now includes the late action, so it differs.
        live = render.build_report(session, uuid.UUID(run_id))
    assert live["review_cutoff_seq"] > cutoff
    live_hash = hashlib.sha256(render.report_bytes(live, "json")).hexdigest()
    assert live_hash != stored[(ReportKind.REVIEWED, ReportFormat.JSON)].content_hash

    # The API serves the stored bytes for the recorded cutoff.
    served = client.get(f"/runs/{run_id}/report", params={"cutoff": cutoff})
    assert hashlib.sha256(served.content).hexdigest() == (
        stored[(ReportKind.REVIEWED, ReportFormat.JSON)].content_hash
    )
    assert served.headers["X-Report-Snapshot"]
    body = json.loads(served.content)
    assert body["content_sha256"] == render.content_hash(body)

    # A cutoff with no snapshot is rendered live (a draft), deterministically.
    one = client.get(f"/runs/{run_id}/report", params={"cutoff": cutoff - 1})
    two = client.get(f"/runs/{run_id}/report", params={"cutoff": cutoff - 1})
    assert one.content == two.content
    assert one.json()["report_kind"] == "draft"
    assert "X-Report-Snapshot" not in one.headers


def test_snapshots_are_immutable(
    session_factory: sessionmaker[Session], finalized: tuple[str, dict[str, str], int]
) -> None:
    for statement in (
        "UPDATE report_snapshots SET content_hash = repeat('0', 64)",
        "DELETE FROM report_snapshots",
    ):
        with session_factory() as session, pytest.raises(DBAPIError, match="IMMUTABLE"):
            session.execute(text(statement))


def test_a_fully_supported_review_is_reviewed_without_open_items(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    _, run_id = paused_run(
        client, session_factory, app_settings, test_url, confirmed_policy_id, "case_001"
    )
    report = client.get(f"/runs/{run_id}/report").json()
    assert report["open_items"] == [], report["open_items"]
    resume(client, run_id)
    assert run_worker(session_factory, app_settings, test_url) == 1
    final = client.get(f"/runs/{run_id}/report").json()
    assert final["review_status"] == "reviewed"
    assert final["review_cutoff_seq"] == 0
    assert client.get(f"/runs/{run_id}").json()["review_status"] == "reviewed"
