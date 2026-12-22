"""Reanalysis creates a new run; the old run and its reviews stay as they were (FR-23)."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from priorauth.config import Settings
from priorauth.db.models import FindingRow, ReviewActionRow, RunDocument
from tests.pipeline import CASES_DIR, run_worker
from tests.review_helpers import finding_ids, paused_run, resume, review, run_status, start_run

pytestmark = pytest.mark.integration

EXTRA_DOC = CASES_DIR / "case_001" / "docs" / "04_followup_visit.txt"


def _state(sf: sessionmaker[Session], run_id: str) -> dict[str, Any]:
    rid = uuid.UUID(run_id)
    with sf() as session:
        return {
            "manifest": sorted(
                (str(r.document_id), r.sha256)
                for r in session.scalars(select(RunDocument).where(RunDocument.run_id == rid))
            ),
            "findings": sorted(
                (r.requirement_key, r.status.value, r.explanation)
                for r in session.scalars(select(FindingRow).where(FindingRow.run_id == rid))
            ),
            "actions": [
                (a.seq, str(a.finding_id), a.action.value, a.reason)
                for a in session.scalars(
                    select(ReviewActionRow)
                    .where(ReviewActionRow.run_id == rid)
                    .order_by(ReviewActionRow.seq)
                )
            ],
        }


def test_adding_a_document_and_rerunning_leaves_the_reviewed_run_untouched(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> None:
    case_id, old_run = paused_run(
        client, session_factory, app_settings, test_url, confirmed_policy_id
    )
    ids = finding_ids(session_factory, old_run)
    review(client, ids["NI.3"], "override", new_status="supported", reason="seen in referral")
    review(client, ids["NI.2"], "follow_up", reason="ask for PT notes")
    before = _state(session_factory, old_run)

    upload = client.post(
        f"/cases/{case_id}/documents",
        files=[("files", ("99_new_note.txt", EXTRA_DOC.read_bytes(), "text/plain"))],
    )
    assert upload.status_code in (200, 201), upload.text
    # Finalize the old run, and start a new one (allowed: the old run is paused, not active).
    # The resume job is claimed first, so the old run is finalized while the new run is
    # queued: the one-active-run-per-case rule must not make them collide.
    resume(client, old_run)
    new_run = start_run(client, case_id)
    assert run_worker(session_factory, app_settings, test_url) == 2

    assert run_status(session_factory, old_run) == "completed"
    assert run_status(session_factory, new_run) == "awaiting_review"
    after = _state(session_factory, old_run)
    assert after == before  # manifest, findings and reviews of the old run are unchanged
    fresh = _state(session_factory, new_run)
    assert len(fresh["manifest"]) == len(before["manifest"]) + 1
    assert fresh["actions"] == []  # reviews never carry over to a new run

    report = client.get(f"/runs/{old_run}/report").json()
    assert report["report_kind"] == "reviewed"
    assert len(report["inputs"]) == len(before["manifest"])
    assert client.get(f"/runs/{new_run}/reviews").json()["review_status"] == "unreviewed"
