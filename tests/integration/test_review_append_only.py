"""Review actions are append-only and validated (FR-21, FR-22, FR-24; plan §4.5, §5.10)."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from priorauth.config import Settings
from priorauth.db.models import AnalysisRun, FindingRow, ReviewActionRow
from tests.review_helpers import finding_ids, paused_run, resume, review

pytestmark = pytest.mark.integration


@pytest.fixture
def paused(
    client: TestClient,
    session_factory: sessionmaker[Session],
    app_settings: Settings,
    confirmed_policy_id: str,
    test_url: str,
) -> str:
    return paused_run(client, session_factory, app_settings, test_url, confirmed_policy_id)[1]


def _count(sf: sessionmaker[Session]) -> int:
    with sf() as session:
        return int(session.scalar(select(func.count()).select_from(ReviewActionRow)) or 0)


def test_confirm_override_and_follow_up_are_stored_and_originals_stay(
    client: TestClient, session_factory: sessionmaker[Session], paused: str
) -> None:
    ids = finding_ids(session_factory, paused)
    with session_factory() as session:
        before = {
            r.id: (r.status, r.explanation)
            for r in session.scalars(
                select(FindingRow).where(FindingRow.run_id == uuid.UUID(paused))
            )
        }

    first = review(client, ids["NI.1"], "confirm")
    second = review(
        client, ids["NI.3"], "override", new_status="supported", reason="Found in fax cover."
    )
    third = review(client, ids["NI.2"], "follow_up", reason="Ask the clinic for PT notes.")

    assert first["seq"] < second["seq"] < third["seq"]
    assert second["new_status"] == "supported"
    assert second["reason"] == "Found in fax cover."
    with session_factory() as session:
        after = {
            r.id: (r.status, r.explanation)
            for r in session.scalars(
                select(FindingRow).where(FindingRow.run_id == uuid.UUID(paused))
            )
        }
        run = session.get(AnalysisRun, uuid.UUID(paused))
        assert run is not None
        assert run.review_status.value == "in_progress"
    assert after == before  # original machine findings are untouched

    listing = client.get(f"/runs/{paused}/reviews").json()
    assert listing["cutoff_seq"] == third["seq"]
    assert [a["seq"] for a in listing["actions"]] == [first["seq"], second["seq"], third["seq"]]
    by_key = {f["requirement_key"]: f for f in listing["findings"]}
    assert by_key["NI.3"]["original_status"] == "not_found"
    assert by_key["NI.3"]["effective_status"] == "supported"
    assert by_key["NI.2"]["open_follow_up"] is True
    assert by_key["NI.4"]["review_marker"] == "not_reviewed"
    assert "NI.2" in listing["open_items"]
    assert "NI.3" not in listing["open_items"]


def test_the_first_action_moves_the_run_to_in_progress(
    client: TestClient, session_factory: sessionmaker[Session], paused: str
) -> None:
    assert client.get(f"/runs/{paused}/reviews").json()["review_status"] == "unreviewed"
    review(client, finding_ids(session_factory, paused)["NI.1"], "confirm")
    assert client.get(f"/runs/{paused}/reviews").json()["review_status"] == "in_progress"


def test_update_and_delete_of_a_review_action_are_blocked(
    client: TestClient, session_factory: sessionmaker[Session], paused: str
) -> None:
    review(client, finding_ids(session_factory, paused)["NI.1"], "confirm")
    for statement in (
        "UPDATE review_actions SET reviewer_ref = 'someone else'",
        "UPDATE review_actions SET action = 'override', new_status = 'supported', reason = 'x'",
        "DELETE FROM review_actions",
    ):
        with session_factory() as session, pytest.raises(DBAPIError, match="IMMUTABLE"):
            session.execute(text(statement))
    assert _count(session_factory) == 1


def test_override_without_reason_or_status_is_rejected(
    client: TestClient, session_factory: sessionmaker[Session], paused: str
) -> None:
    fid = finding_ids(session_factory, paused)["NI.3"]
    review(client, fid, "override", new_status="supported", expected=422)
    review(client, fid, "override", new_status="supported", reason="   ", expected=422)
    review(client, fid, "override", reason="no status given", expected=422)
    review(client, fid, "confirm", new_status="supported", expected=422)  # only overrides
    review(client, fid, "override", new_status="approved", reason="x", expected=422)
    review(client, fid, "confirm", reviewer_ref="   ", expected=422)
    assert _count(session_factory) == 0


def test_the_database_itself_rejects_an_override_without_reason(
    session_factory: sessionmaker[Session], paused: str
) -> None:
    fid = finding_ids(session_factory, paused)["NI.3"]
    with session_factory() as session, pytest.raises(IntegrityError, match="override_has"):
        session.execute(
            text(
                "INSERT INTO review_actions (id, run_id, finding_id, reviewer_ref, action, "
                "new_status, reason, event_key) VALUES (:id, :run, :finding, 'r', 'override', "
                "'supported', '  ', 'raw-1')"
            ),
            {"id": uuid.uuid4(), "run": paused, "finding": fid},
        )


def test_duplicate_event_key_returns_the_original_and_writes_nothing(
    client: TestClient, session_factory: sessionmaker[Session], paused: str
) -> None:
    ids = finding_ids(session_factory, paused)
    first = review(client, ids["NI.2"], "follow_up", event_key="ev-dup", reason="call clinic")
    again = review(
        client, ids["NI.2"], "follow_up", event_key="ev-dup", reason="call clinic", expected=200
    )
    assert again == first
    # Even a retried request that differs (e.g. a re-typed reason) gets the original back.
    retyped = review(client, ids["NI.2"], "confirm", event_key="ev-dup", expected=200)
    assert retyped["id"] == first["id"]
    # The same key for another finding is a client bug, not a retry.
    review(client, ids["NI.1"], "confirm", event_key="ev-dup", expected=409)
    assert _count(session_factory) == 1


def test_a_finding_of_another_run_cannot_be_targeted_and_unknown_findings_404(
    client: TestClient, session_factory: sessionmaker[Session], paused: str
) -> None:
    review(client, str(uuid.uuid4()), "confirm", expected=404)
    ids = finding_ids(session_factory, paused)
    with session_factory() as session, pytest.raises(IntegrityError, match="fk_review_actions"):
        session.execute(
            text(
                "INSERT INTO review_actions (id, run_id, finding_id, reviewer_ref, action, "
                "event_key) VALUES (:id, :run, :finding, 'r', 'confirm', 'raw-2')"
            ),
            {"id": uuid.uuid4(), "run": uuid.uuid4(), "finding": ids["NI.1"]},
        )


def test_actions_are_closed_once_finalization_is_requested(
    client: TestClient, session_factory: sessionmaker[Session], paused: str
) -> None:
    ids = finding_ids(session_factory, paused)
    review(client, ids["NI.1"], "confirm", event_key="ev-before")
    resume(client, paused)
    review(client, ids["NI.2"], "confirm", expected=409)
    # A retry of an action recorded before the request still returns the original.
    review(client, ids["NI.1"], "confirm", event_key="ev-before", expected=200)
    assert _count(session_factory) == 1
