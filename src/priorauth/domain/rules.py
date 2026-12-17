"""Deterministic rule engine (FR-09, FR-16, FR-17, FR-19; plan §5.7).

Python judges; the model only reads. For each leaf, the predicate classifies every related
fact as one of:

- SUPPORT     the fact meets every constraint
- CONTRADICT  the fact is materially inconsistent with the requirement (e.g. the other side)
- AMBIGUOUS   a critical value is unclear and resolving it could make the fact support
- UNMET       the fact is related but cannot support (negated, wrong temporal state,
              no explicit duration, undated, outside the window, ...)

The leaf status is then, in order: any CONTRADICT -> conflicting; any SUPPORT -> supported;
any AMBIGUOUS -> needs_review; any UNMET -> insufficient; nothing related -> not_found.
Finally the coverage rule turns not_found / insufficient into needs_review when a manifest
document could not be read. A status is never improved by uncertainty.

Groups and applicability gates follow the precedence tables in §5.7. Every node gets a
finding with an explanation that refers to facts by ID, and calculation details that keep
the operands and results.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict

from priorauth.domain.enums import Laterality, Pathway, Status, TemporalState, TreatmentResponse
from priorauth.domain.facts import Fact
from priorauth.domain.policy import (
    AllGroup,
    AnyGroup,
    ApplicabilityGate,
    EventWithinDaysBeforeRequest,
    ExplicitDurationAtLeast,
    FactPresent,
    LateralityConsistent,
    Leaf,
    PathwayCondition,
    Policy,
    Predicate,
)


class CaseContext(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    pathway: Pathway | None  # None: unknown, so applicability is unknown
    laterality: Laterality
    request_date: date


class Coverage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    unreadable_documents: tuple[str, ...] = ()  # display names of documents that failed


class Finding(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    requirement_id: str
    status: Status
    supports: tuple[str, ...] = ()
    contradicts: tuple[str, ...] = ()
    contextual: tuple[str, ...] = ()
    explanation: str
    clarification_question: str | None = None
    calculation: dict[str, Any]


# ------------------------------------------------------------------ group precedence (§5.7)

_ALL_ORDER = (Status.CONFLICTING, Status.NEEDS_REVIEW, Status.NOT_FOUND, Status.INSUFFICIENT)
_ANY_ORDER = (Status.NEEDS_REVIEW, Status.CONFLICTING, Status.INSUFFICIENT, Status.NOT_FOUND)


def combine_all(children: Iterable[Status]) -> Status:
    applicable = [s for s in children if s is not Status.NOT_APPLICABLE]
    if not applicable:
        return Status.NOT_APPLICABLE
    if all(s is Status.SUPPORTED for s in applicable):
        return Status.SUPPORTED
    return next(s for s in _ALL_ORDER if s in applicable)


def combine_any(children: Iterable[Status]) -> Status:
    applicable = [s for s in children if s is not Status.NOT_APPLICABLE]
    if not applicable:
        return Status.NOT_APPLICABLE
    if Status.SUPPORTED in applicable:
        return Status.SUPPORTED
    return next(s for s in _ANY_ORDER if s in applicable)


def apply_coverage(status: Status, coverage: Coverage) -> Status:
    """FR-19: with an unreadable document, a gap is never reported as a confirmed gap."""
    if coverage.unreadable_documents and status in (Status.NOT_FOUND, Status.INSUFFICIENT):
        return Status.NEEDS_REVIEW
    return status


# ------------------------------------------------------------------ fact assessment


class Outcome(StrEnum):
    SUPPORT = "support"
    CONTRADICT = "contradict"
    AMBIGUOUS = "ambiguous"
    UNMET = "unmet"


@dataclass(frozen=True)
class Assessment:
    fact_id: str
    outcome: Outcome
    reason: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LeafResult:
    assessments: list[Assessment]
    extra: dict[str, Any] = field(default_factory=dict)
    forced_status: Status | None = None  # e.g. the order's side is unknown
    forced_reason: str | None = None


# Phrases read as "F2 (no explicit duration)", so they work for one fact or several.
REASON_TEXT = {
    "meets_all_constraints": "meets every constraint",
    "negated": "documented as absent or not done",
    "temporal_state_not_allowed": "time frame does not count, e.g. planned or historical",
    "temporal_state_unknown": "unclear whether planned, ongoing or completed",
    "response_unknown": "does not say how the symptoms responded",
    "no_explicit_duration": "no explicit duration",
    "duration_below_minimum": "stated duration is below the minimum",
    "undated": "no stated date",
    "date_ambiguous": "date cannot be read unambiguously",
    "outside_window": "dated outside the allowed window",
    "after_request": "dated after the request",
    "same_side": "on the ordered side",
    "opposite_side": "on the opposite side to the order",
    "side_not_stated": "no side stated",
    "side_partially_matches": "does not refer to exactly the ordered side",
}

_STATUS_LABEL = {
    Status.SUPPORTED: "Supported",
    Status.INSUFFICIENT: "Insufficient",
    Status.NOT_FOUND: "Not found",
    Status.CONFLICTING: "Conflicting",
    Status.NEEDS_REVIEW: "Needs review",
    Status.NOT_APPLICABLE: "Not applicable",
}

_QUESTION_STATUSES = frozenset(
    {Status.INSUFFICIENT, Status.NOT_FOUND, Status.CONFLICTING, Status.NEEDS_REVIEW}
)


def _norm(text: str | None) -> str | None:
    return " ".join(text.lower().split()) if text is not None else None


def _site_matches(wanted: str | None, fact: Fact) -> bool:
    return wanted is None or _norm(fact.body_site) == _norm(wanted)


def _temporal_check(
    allowed: frozenset[TemporalState] | None, fact: Fact
) -> tuple[Outcome, str] | None:
    """None when the temporal state is acceptable."""
    if allowed is None or fact.temporal_state in allowed:
        return None
    if fact.temporal_state is TemporalState.UNKNOWN:
        return Outcome.AMBIGUOUS, "temporal_state_unknown"
    return Outcome.UNMET, "temporal_state_not_allowed"


def _fact_present(p: FactPresent, facts: Sequence[Fact], _case: CaseContext) -> LeafResult:
    out: list[Assessment] = []
    for f in facts:
        if f.fact_type is not p.fact_type or not _site_matches(p.body_site, f):
            continue
        details: dict[str, Any] = {"temporal_state": f.temporal_state.value, "negated": f.negated}
        if p.require_known_response:
            details["response"] = f.response.value if f.response else None
        if f.negated:
            out.append(Assessment(f.fact_id, Outcome.UNMET, "negated", details))
            continue
        temporal = _temporal_check(p.temporal_states, f)
        if temporal:
            out.append(Assessment(f.fact_id, temporal[0], temporal[1], details))
        elif p.require_known_response and f.response in (None, TreatmentResponse.UNKNOWN):
            out.append(Assessment(f.fact_id, Outcome.AMBIGUOUS, "response_unknown", details))
        else:
            out.append(Assessment(f.fact_id, Outcome.SUPPORT, "meets_all_constraints", details))
    return LeafResult(out)


def _explicit_duration(
    p: ExplicitDurationAtLeast, facts: Sequence[Fact], _case: CaseContext
) -> LeafResult:
    out: list[Assessment] = []
    for f in facts:
        if f.fact_type is not p.fact_type or not _site_matches(p.body_site, f):
            continue
        days = f.duration.min_days if f.duration else None
        details: dict[str, Any] = {
            "temporal_state": f.temporal_state.value,
            "negated": f.negated,
            "duration_value": f.duration.value if f.duration else None,
            "duration_unit": f.duration.unit.value if f.duration else None,
            "duration_days": days,
            "min_days": p.min_days,
            "meets_minimum": days is not None and days >= p.min_days,
        }
        temporal = _temporal_check(p.temporal_states, f)
        # UNMET reasons first: when no reading of the ambiguity could make the fact pass,
        # the honest status is insufficient, not needs_review.
        if f.negated:
            out.append(Assessment(f.fact_id, Outcome.UNMET, "negated", details))
        elif days is None:
            out.append(Assessment(f.fact_id, Outcome.UNMET, "no_explicit_duration", details))
        elif days < p.min_days:
            out.append(Assessment(f.fact_id, Outcome.UNMET, "duration_below_minimum", details))
        elif temporal:
            out.append(Assessment(f.fact_id, temporal[0], temporal[1], details))
        else:
            out.append(Assessment(f.fact_id, Outcome.SUPPORT, "meets_all_constraints", details))
    # Durations of separate facts are never added up: that would infer a continuous course.
    return LeafResult(out, {"durations_summed": False})


def _event_window(
    p: EventWithinDaysBeforeRequest, facts: Sequence[Fact], case: CaseContext
) -> LeafResult:
    out: list[Assessment] = []
    for f in facts:
        if f.fact_type is not p.fact_type or not _site_matches(p.body_site, f):
            continue
        if p.imaging_modality is not None and f.imaging_modality is not p.imaging_modality:
            continue
        days_before = (case.request_date - f.event_date).days if f.event_date else None
        details: dict[str, Any] = {
            "temporal_state": f.temporal_state.value,
            "negated": f.negated,
            "event_date": f.event_date.isoformat() if f.event_date else None,
            "date_text_present": f.date_text is not None,
            "request_date": case.request_date.isoformat(),
            "days_before_request": days_before,
            "max_days": p.max_days,
        }
        if f.negated:
            outcome, reason = Outcome.UNMET, "negated"
        elif f.temporal_state is TemporalState.PLANNED:
            outcome, reason = Outcome.UNMET, "temporal_state_not_allowed"
        elif days_before is None and f.date_text is None:
            outcome, reason = Outcome.UNMET, "undated"
        elif days_before is None:
            # A date is mentioned but could not be read explicitly: it never passes a threshold.
            outcome, reason = Outcome.AMBIGUOUS, "date_ambiguous"
        elif days_before < 0:
            outcome, reason = Outcome.UNMET, "after_request"
        elif days_before > p.max_days:
            outcome, reason = Outcome.UNMET, "outside_window"
        elif f.temporal_state is TemporalState.UNKNOWN:
            outcome, reason = Outcome.AMBIGUOUS, "temporal_state_unknown"
        else:
            outcome, reason = Outcome.SUPPORT, "meets_all_constraints"
        out.append(Assessment(f.fact_id, outcome, reason, details))
    return LeafResult(out)


_OPPOSITE = {Laterality.LEFT: Laterality.RIGHT, Laterality.RIGHT: Laterality.LEFT}


def _laterality(p: LateralityConsistent, facts: Sequence[Fact], case: CaseContext) -> LeafResult:
    out: list[Assessment] = []
    for f in facts:
        if f.fact_type not in p.fact_types or not _site_matches(p.body_site, f):
            continue
        details: dict[str, Any] = {"fact_laterality": f.laterality.value, "negated": f.negated}
        if f.negated:
            outcome, reason = Outcome.UNMET, "negated"
        elif f.laterality is Laterality.UNKNOWN:
            outcome, reason = Outcome.UNMET, "side_not_stated"
        elif f.laterality is case.laterality:
            outcome, reason = Outcome.SUPPORT, "same_side"
        elif _OPPOSITE.get(case.laterality) is f.laterality:
            outcome, reason = Outcome.CONTRADICT, "opposite_side"
        else:
            outcome, reason = Outcome.UNMET, "side_partially_matches"
        out.append(Assessment(f.fact_id, outcome, reason, details))

    extra = {"order_laterality": case.laterality.value}
    if case.laterality is Laterality.UNKNOWN:
        return LeafResult(out, extra, Status.NEEDS_REVIEW, "the side on the order is unknown")
    return LeafResult(out, extra)


_PREDICATES: dict[type[BaseModel], Callable[[Any, Sequence[Fact], CaseContext], LeafResult]] = {
    FactPresent: _fact_present,
    ExplicitDurationAtLeast: _explicit_duration,
    EventWithinDaysBeforeRequest: _event_window,
    LateralityConsistent: _laterality,
}


# ------------------------------------------------------------------ evaluation


def evaluate(
    policy: Policy,
    facts: Sequence[Fact],
    case: CaseContext,
    coverage: Coverage | None = None,
) -> tuple[Finding, ...]:
    """Evaluate every node. Findings come back in depth-first pre-order from the root."""
    evaluator = _Evaluator(policy, facts, case, coverage or Coverage())
    evaluator.node(policy.root)
    return tuple(evaluator.results[n.id] for n in policy.walk())


class _Evaluator:
    def __init__(
        self, policy: Policy, facts: Sequence[Fact], case: CaseContext, coverage: Coverage
    ) -> None:
        self.policy = policy
        self.facts = facts
        self.case = case
        self.coverage = coverage
        self.results: dict[str, Finding] = {}

    def node(self, node_id: str) -> Status:
        node = self.policy.node(node_id)
        if isinstance(node, Leaf):
            finding = self._leaf(node)
        elif isinstance(node, AllGroup | AnyGroup):
            finding = self._group(node)
        else:
            finding = self._gate(node)
        self.results[node_id] = finding
        return finding.status

    def _leaf(self, node: Leaf) -> Finding:
        predicate: Predicate = node.predicate
        result = _PREDICATES[type(predicate)](predicate, self.facts, self.case)
        by_outcome = {o: [a.fact_id for a in result.assessments if a.outcome is o] for o in Outcome}

        if result.forced_status is not None:
            status = result.forced_status
        elif by_outcome[Outcome.CONTRADICT]:
            status = Status.CONFLICTING
        elif by_outcome[Outcome.SUPPORT]:
            status = Status.SUPPORTED
        elif by_outcome[Outcome.AMBIGUOUS]:
            status = Status.NEEDS_REVIEW
        elif by_outcome[Outcome.UNMET]:
            status = Status.INSUFFICIENT
        else:
            status = Status.NOT_FOUND

        calculation: dict[str, Any] = {
            "kind": "leaf",
            "rule": predicate.name,
            "params": _params(predicate),
            "facts": [
                {"fact_id": a.fact_id, "outcome": a.outcome.value, "reason": a.reason, **a.details}
                for a in result.assessments
            ],
            **result.extra,
        }
        explanation = _leaf_explanation(status, result)

        final = apply_coverage(status, self.coverage)
        if self.coverage.unreadable_documents:
            calculation["coverage"] = {
                "unreadable_documents": list(self.coverage.unreadable_documents),
                "original_status": status.value,
                "status_changed": final is not status,
            }
        if final is not status:
            names = ", ".join(self.coverage.unreadable_documents)
            explanation = (
                f"{_STATUS_LABEL[final]}: {explanation} Not every document could be read "
                f"({names}), so this gap cannot be confirmed."
            )

        return Finding(
            requirement_id=node.id,
            status=final,
            supports=tuple(by_outcome[Outcome.SUPPORT]),
            contradicts=tuple(by_outcome[Outcome.CONTRADICT]),
            contextual=tuple(by_outcome[Outcome.AMBIGUOUS] + by_outcome[Outcome.UNMET]),
            explanation=explanation,
            clarification_question=(
                node.clarification_question if final in _QUESTION_STATUSES else None
            ),
            calculation=calculation,
        )

    def _group(self, node: AllGroup | AnyGroup) -> Finding:
        children = {child: self.node(child) for child in node.children}
        combine = combine_all if isinstance(node, AllGroup) else combine_any
        status = combine(children.values())
        return Finding(
            requirement_id=node.id,
            status=status,
            explanation=_group_explanation(node.kind, status, children),
            calculation={
                "kind": node.kind,
                "rule": node.kind,
                "children": {k: v.value for k, v in children.items()},
            },
        )

    def _gate(self, node: ApplicabilityGate) -> Finding:
        applies = _condition_holds(node.condition, self.case)
        calculation: dict[str, Any] = {
            "kind": "applicability",
            "rule": "applicability",
            "condition": node.condition.model_dump(mode="json"),
            "case_value": self.case.pathway.value if self.case.pathway else None,
            "applies": applies,
        }
        wanted = node.condition.equals.value
        if applies is True:
            status = self.node(node.child)
            explanation = (
                f"{_STATUS_LABEL[status]}: applies because the case pathway is {wanted}; "
                f"follows {node.child}."
            )
        elif applies is False:
            status = Status.NOT_APPLICABLE
            explanation = (
                f"Not applicable: the case pathway is {calculation['case_value']}, not {wanted}."
            )
            self._inherit(node.child, status, node.id)
        else:
            status = Status.NEEDS_REVIEW
            explanation = (
                f"Needs review: the case pathway is unknown, so it is unclear whether the "
                f"{wanted} requirements apply."
            )
            self._inherit(node.child, status, node.id)
        return Finding(
            requirement_id=node.id, status=status, explanation=explanation, calculation=calculation
        )

    def _inherit(self, node_id: str, status: Status, gate_id: str) -> None:
        """Give a whole subtree the gate's status (not_applicable or needs_review)."""
        reason = (
            "outside the applicable pathway"
            if status is Status.NOT_APPLICABLE
            else "applicability is unknown"
        )
        node = self.policy.node(node_id)
        self.results[node_id] = Finding(
            requirement_id=node_id,
            status=status,
            explanation=f"{_STATUS_LABEL[status]}: {reason} ({gate_id}).",
            calculation={"kind": node.kind, "rule": "inherited_from_gate", "gate": gate_id},
        )
        for child in self.policy.children(node_id):
            self._inherit(child, status, gate_id)


def _condition_holds(condition: PathwayCondition, case: CaseContext) -> bool | None:
    if case.pathway is None:
        return None
    return case.pathway is condition.equals


def _params(predicate: Predicate) -> dict[str, Any]:
    params = predicate.model_dump(mode="json", exclude={"name"})
    # frozensets dump in arbitrary order; sort so calculations (and report hashes) are stable.
    return {k: sorted(v) if isinstance(v, list) else v for k, v in params.items()}


def _leaf_explanation(status: Status, result: LeafResult) -> str:
    label = _STATUS_LABEL[status]
    if result.forced_reason is not None:
        return f"{label}: {result.forced_reason}."
    if not result.assessments:
        return f"{label}: no related documentation was found in the processed documents."

    def describe(outcomes: Sequence[Outcome]) -> list[str]:
        by_reason: dict[str, list[str]] = {}
        for a in result.assessments:
            if a.outcome in outcomes:
                by_reason.setdefault(a.reason, []).append(a.fact_id)
        return [f"{', '.join(ids)} ({REASON_TEXT[reason]})" for reason, ids in by_reason.items()]

    if status is Status.SUPPORTED:
        parts = describe([Outcome.SUPPORT])
    elif status is Status.CONFLICTING:
        parts = describe([Outcome.CONTRADICT]) + describe([Outcome.SUPPORT])
    else:
        parts = describe([Outcome.AMBIGUOUS, Outcome.UNMET])
    return f"{label}: {'; '.join(parts)}."


def _group_explanation(kind: str, status: Status, children: dict[str, Status]) -> str:
    label = _STATUS_LABEL[status]
    if status is Status.NOT_APPLICABLE:
        return "Not applicable: no sub-requirement applies to this case."
    if status is Status.SUPPORTED:
        if kind == "all":
            return "Supported: every applicable sub-requirement is supported."
        ids = [k for k, v in children.items() if v is Status.SUPPORTED]
        return f"Supported: at least one alternative is supported ({', '.join(ids)})."
    ids = [k for k, v in children.items() if v is status]
    return f"{label}: determined by {', '.join(ids)}."
