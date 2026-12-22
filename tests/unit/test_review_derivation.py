"""Effective status at a review cutoff and the run's review status (FR-22, FR-25; plan §4.6)."""

import random

import pytest
from hypothesis import given
from hypothesis import strategies as st

from priorauth.domain.enums import ReviewAction, RunReviewStatus, Status
from priorauth.domain.review import (
    NOT_REVIEWED,
    OPEN_STATUSES,
    ReviewEvent,
    effective_findings,
    run_review_status,
)

ORIGINALS = {"a": Status.INSUFFICIENT, "b": Status.SUPPORTED, "c": Status.NOT_FOUND}


def _ev(seq: int, key: str, action: ReviewAction, new: Status | None = None) -> ReviewEvent[str]:
    return ReviewEvent(seq=seq, finding_id=key, action=action, new_status=new)


def test_no_actions_keeps_the_original_status_marked_not_reviewed() -> None:
    result = effective_findings(ORIGINALS, [], cutoff_seq=10)
    for key, original in ORIGINALS.items():
        item = result[key]
        assert item.effective_status is original
        assert item.original_status is original
        assert not item.reviewed
        assert item.marker == NOT_REVIEWED
        assert item.latest is None
    assert result["a"].open_item  # insufficient is an open item
    assert not result["b"].open_item


def test_confirm_keeps_original_and_override_sets_new_status() -> None:
    actions = [
        _ev(1, "a", ReviewAction.CONFIRM),
        _ev(2, "c", ReviewAction.OVERRIDE, Status.SUPPORTED),
    ]
    result = effective_findings(ORIGINALS, actions, cutoff_seq=2)
    assert result["a"].effective_status is Status.INSUFFICIENT
    assert result["a"].marker == "confirmed"
    assert result["c"].effective_status is Status.SUPPORTED
    assert result["c"].original_status is Status.NOT_FOUND
    assert result["c"].marker == "overridden"
    assert not result["c"].open_item


def test_actions_after_the_cutoff_are_ignored() -> None:
    actions = [
        _ev(1, "c", ReviewAction.OVERRIDE, Status.SUPPORTED),
        _ev(5, "c", ReviewAction.OVERRIDE, Status.CONFLICTING),
    ]
    assert effective_findings(ORIGINALS, actions, 1)["c"].effective_status is Status.SUPPORTED
    assert effective_findings(ORIGINALS, actions, 4)["c"].effective_status is Status.SUPPORTED
    assert effective_findings(ORIGINALS, actions, 5)["c"].effective_status is Status.CONFLICTING
    assert effective_findings(ORIGINALS, actions, 0)["c"].effective_status is Status.NOT_FOUND


def test_follow_up_is_an_open_item_even_when_supported_and_a_later_confirm_closes_it() -> None:
    actions = [_ev(1, "b", ReviewAction.FOLLOW_UP)]
    item = effective_findings(ORIGINALS, actions, 1)["b"]
    assert item.effective_status is Status.SUPPORTED
    assert item.open_follow_up
    assert item.open_item
    assert item.marker == "follow_up"

    closed = effective_findings(ORIGINALS, [*actions, _ev(2, "b", ReviewAction.CONFIRM)], 2)["b"]
    assert not closed.open_follow_up
    assert not closed.open_item


def test_follow_up_after_an_override_keeps_the_overridden_status() -> None:
    actions = [
        _ev(1, "c", ReviewAction.OVERRIDE, Status.SUPPORTED),
        _ev(2, "c", ReviewAction.FOLLOW_UP),
    ]
    item = effective_findings(ORIGINALS, actions, 2)["c"]
    assert item.effective_status is Status.SUPPORTED
    assert item.open_follow_up
    assert item.latest is not None
    assert item.latest.seq == 2


def test_confirm_after_an_override_returns_to_the_original_status() -> None:
    actions = [
        _ev(1, "c", ReviewAction.OVERRIDE, Status.SUPPORTED),
        _ev(2, "c", ReviewAction.CONFIRM),
    ]
    assert effective_findings(ORIGINALS, actions, 2)["c"].effective_status is Status.NOT_FOUND


def test_actions_for_unknown_findings_are_ignored_and_input_order_does_not_matter() -> None:
    actions = [
        _ev(3, "c", ReviewAction.OVERRIDE, Status.NEEDS_REVIEW),
        _ev(1, "zzz", ReviewAction.CONFIRM),
        _ev(2, "c", ReviewAction.OVERRIDE, Status.SUPPORTED),
    ]
    result = effective_findings(ORIGINALS, actions, 3)
    assert set(result) == set(ORIGINALS)
    assert result["c"].effective_status is Status.NEEDS_REVIEW


def test_override_without_status_is_rejected() -> None:
    with pytest.raises(ValueError, match="new status"):
        effective_findings(ORIGINALS, [_ev(1, "a", ReviewAction.OVERRIDE)], 1)


@pytest.mark.parametrize(
    ("has_actions", "finalized", "open_items", "expected"),
    [
        (False, False, 0, RunReviewStatus.UNREVIEWED),
        (False, False, 3, RunReviewStatus.UNREVIEWED),
        (True, False, 0, RunReviewStatus.IN_PROGRESS),
        (True, False, 2, RunReviewStatus.IN_PROGRESS),
        (True, True, 0, RunReviewStatus.REVIEWED),
        (True, True, 1, RunReviewStatus.REVIEWED_WITH_OPEN_ITEMS),
        (False, True, 0, RunReviewStatus.REVIEWED),
        (False, True, 4, RunReviewStatus.REVIEWED_WITH_OPEN_ITEMS),
    ],
)
def test_run_review_status_rules(
    has_actions: bool, finalized: bool, open_items: int, expected: RunReviewStatus
) -> None:
    assert (
        run_review_status(has_actions=has_actions, finalized=finalized, open_items=open_items)
        is expected
    )


# ---------------------------------------------------------------- properties

_keys = st.sampled_from(list(ORIGINALS))
_status = st.sampled_from(list(Status))
_event = st.builds(
    lambda key, action, status: (key, action, status if action is ReviewAction.OVERRIDE else None),
    _keys,
    st.sampled_from(list(ReviewAction)),
    _status,
)
_events = st.lists(_event, max_size=12).map(
    lambda items: [
        ReviewEvent(seq=i + 1, finding_id=k, action=a, new_status=n)
        for i, (k, a, n) in enumerate(items)
    ]
)


@given(_events, st.integers(min_value=0, max_value=15), st.randoms())
def test_derivation_is_order_independent_and_ignores_later_actions(
    events: list[ReviewEvent[str]], cutoff: int, rnd: random.Random
) -> None:
    shuffled = list(events)
    rnd.shuffle(shuffled)
    result = effective_findings(ORIGINALS, shuffled, cutoff)
    assert result == effective_findings(ORIGINALS, events, cutoff)
    assert result == effective_findings(ORIGINALS, [e for e in events if e.seq <= cutoff], cutoff)


@given(_events, st.integers(min_value=0, max_value=15))
def test_original_status_never_changes_and_the_latest_action_decides(
    events: list[ReviewEvent[str]], cutoff: int
) -> None:
    result = effective_findings(ORIGINALS, events, cutoff)
    for key, item in result.items():
        assert item.original_status is ORIGINALS[key]
        applicable = [e for e in events if e.finding_id == key and e.seq <= cutoff]
        if not applicable:
            assert item.effective_status is ORIGINALS[key]
            assert not item.reviewed
            continue
        latest = applicable[-1]
        assert item.latest == latest
        assert item.open_follow_up == (latest.action is ReviewAction.FOLLOW_UP)
        if latest.action is ReviewAction.OVERRIDE:
            assert item.effective_status is latest.new_status
        if latest.action is ReviewAction.CONFIRM:
            assert item.effective_status is ORIGINALS[key]
        assert item.open_item == (item.open_follow_up or item.effective_status in OPEN_STATUSES)
