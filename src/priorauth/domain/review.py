"""Deriving reviewed status from append-only review actions (FR-22, plan §4.6). Pure.

The original finding never changes. A reviewer's actions are events ordered by `seq`; the
*effective* view of a finding at cutoff N is derived from its actions with `seq <= N`:

- `confirm`: the reviewer agrees with the machine: the original status.
- `override`: the action's `new_status` (a reason is mandatory, enforced by the DB too).
- `follow_up`: the status stays what the last confirm/override (or the machine) made it, and
  the finding carries an open follow-up flag until a later confirm or override closes it.
  (The plan's table says "the original status"; keeping an earlier override instead means a
  follow-up note never silently reverts a reasoned human decision.)
- no action: the original status, marked "not reviewed".

An *open item* is a leaf finding whose effective status still needs documentation work
(insufficient, not_found, conflicting, needs_review) or that has an open follow-up.
"Reviewed" never means "authorized".
"""

from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from priorauth.domain.enums import ReviewAction, RunReviewStatus, Status

OPEN_STATUSES = frozenset(
    {Status.INSUFFICIENT, Status.NOT_FOUND, Status.CONFLICTING, Status.NEEDS_REVIEW}
)

NOT_REVIEWED = "not_reviewed"
_MARKERS = {
    ReviewAction.CONFIRM: "confirmed",
    ReviewAction.OVERRIDE: "overridden",
    ReviewAction.FOLLOW_UP: "follow_up",
}


@dataclass(frozen=True)
class ReviewEvent[K: Hashable]:
    seq: int
    finding_id: K
    action: ReviewAction
    new_status: Status | None = None


@dataclass(frozen=True)
class EffectiveFinding[K: Hashable]:
    finding_id: K
    original_status: Status
    effective_status: Status
    latest: ReviewEvent[K] | None  # the latest action with seq <= cutoff
    open_follow_up: bool

    @property
    def reviewed(self) -> bool:
        return self.latest is not None

    @property
    def marker(self) -> str:
        """`not_reviewed`, `confirmed`, `overridden` or `follow_up` (the latest action)."""
        return _MARKERS[self.latest.action] if self.latest else NOT_REVIEWED

    @property
    def open_item(self) -> bool:
        return self.open_follow_up or self.effective_status in OPEN_STATUSES


def is_leaf_finding(calculation: Mapping[str, Any]) -> bool:
    """Only leaf requirements are open items: groups and gates summarize their leaves, so
    listing them too would count one documentation gap several times."""
    return calculation.get("kind") == "leaf"


def effective_findings[K: Hashable](
    originals: Mapping[K, Status],
    actions: Iterable[ReviewEvent[K]],
    cutoff_seq: int,
) -> dict[K, EffectiveFinding[K]]:
    """The effective view of every finding in `originals` as of `cutoff_seq`.

    Actions after the cutoff, and actions for findings not in `originals`, are ignored.
    Actions are applied in `seq` order whatever order they are given in.
    """
    status = dict(originals)
    latest: dict[K, ReviewEvent[K]] = {}
    follow_up: dict[K, bool] = dict.fromkeys(originals, False)
    for event in sorted(actions, key=lambda e: e.seq):
        key = event.finding_id
        if event.seq > cutoff_seq or key not in originals:
            continue
        latest[key] = event
        if event.action is ReviewAction.CONFIRM:
            status[key] = originals[key]
            follow_up[key] = False
        elif event.action is ReviewAction.OVERRIDE:
            if event.new_status is None:
                raise ValueError("an override needs a new status")
            status[key] = event.new_status
            follow_up[key] = False
        else:
            follow_up[key] = True
    return {
        key: EffectiveFinding(
            finding_id=key,
            original_status=original,
            effective_status=status[key],
            latest=latest.get(key),
            open_follow_up=follow_up[key],
        )
        for key, original in originals.items()
    }


def run_review_status(*, has_actions: bool, finalized: bool, open_items: int) -> RunReviewStatus:
    """The run's review status (plan §4.6)."""
    if finalized:
        return RunReviewStatus.REVIEWED_WITH_OPEN_ITEMS if open_items else RunReviewStatus.REVIEWED
    return RunReviewStatus.IN_PROGRESS if has_actions else RunReviewStatus.UNREVIEWED
