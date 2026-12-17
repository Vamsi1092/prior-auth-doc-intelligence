"""Property tests that lock in the §5.7 semantics (hypothesis)."""

from datetime import timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from priorauth.domain.enums import (
    DurationUnit,
    FactType,
    ImagingModality,
    Laterality,
    Pathway,
    Status,
    TemporalState,
    TreatmentResponse,
)
from priorauth.domain.facts import Duration, Fact
from priorauth.domain.rules import Coverage, apply_coverage, combine_all, combine_any, evaluate
from tests.builders import REQUEST_DATE, case, demo_policy

POLICY = demo_policy()
statuses = st.lists(st.sampled_from(Status), min_size=1, max_size=8)


@st.composite
def facts(draw: st.DrawFn) -> Fact:
    has_date = draw(st.booleans())
    return Fact(
        fact_id=f"F{draw(st.integers(1, 10_000))}",
        document_id="D1",
        segment_id="S-1",
        quote="q",
        description="d",
        fact_type=draw(st.sampled_from(FactType)),
        body_site=draw(st.sampled_from(["knee", "Knee", "shoulder", None])),
        imaging_modality=draw(st.none() | st.sampled_from(ImagingModality)),
        response=draw(st.none() | st.sampled_from(TreatmentResponse)),
        laterality=draw(st.sampled_from(Laterality)),
        negated=draw(st.booleans()),
        temporal_state=draw(st.sampled_from(TemporalState)),
        date_text=draw(st.none() | st.just("some date")),
        event_date=(
            REQUEST_DATE - timedelta(days=draw(st.integers(-30, 400))) if has_date else None
        ),
        duration=draw(
            st.none()
            | st.builds(Duration, value=st.integers(1, 12), unit=st.sampled_from(DurationUnit))
        ),
    )


fact_lists = st.lists(facts(), max_size=8)


@given(statuses)
def test_all_group_is_never_supported_while_an_applicable_child_is_not(
    children: list[Status],
) -> None:
    applicable = [s for s in children if s is not Status.NOT_APPLICABLE]
    if any(s is not Status.SUPPORTED for s in applicable):
        assert combine_all(children) is not Status.SUPPORTED


@given(statuses)
def test_any_group_is_supported_iff_some_child_is(children: list[Status]) -> None:
    assert (combine_any(children) is Status.SUPPORTED) == (Status.SUPPORTED in children)


@given(statuses)
def test_groups_are_not_applicable_only_when_every_child_is(children: list[Status]) -> None:
    all_na = all(s is Status.NOT_APPLICABLE for s in children)
    assert (combine_all(children) is Status.NOT_APPLICABLE) == all_na
    assert (combine_any(children) is Status.NOT_APPLICABLE) == all_na


@settings(max_examples=150)
@given(fact_lists, st.sampled_from(Laterality))
def test_unknown_applicability_never_yields_not_applicable(
    fs: list[Fact], laterality: Laterality
) -> None:
    findings = evaluate(POLICY, fs, case(pathway=None, laterality=laterality), Coverage())
    assert all(f.status is not Status.NOT_APPLICABLE for f in findings)


@given(st.sampled_from(Status))
def test_coverage_rule_never_improves_a_status(status: Status) -> None:
    after = apply_coverage(status, Coverage(unreadable_documents=("x.pdf",)))
    if status in (Status.NOT_FOUND, Status.INSUFFICIENT):
        assert after is Status.NEEDS_REVIEW
    else:
        assert after is status


@settings(max_examples=150)
@given(fact_lists, st.sampled_from(Pathway))
def test_coverage_failure_only_moves_leaves_towards_review(
    fs: list[Fact], pathway: Pathway
) -> None:
    ctx = case(pathway=pathway)
    before = {f.requirement_id: f.status for f in evaluate(POLICY, fs, ctx, Coverage())}
    after = evaluate(POLICY, fs, ctx, Coverage(unreadable_documents=("x.pdf",)))
    for finding in after:
        old = before[finding.requirement_id]
        if old is not finding.status:
            assert finding.status is Status.NEEDS_REVIEW
        if old is Status.SUPPORTED:
            assert finding.status is Status.SUPPORTED or finding.requirement_id in {
                "ROOT",
                "GATE.NI",
                "NI",
                "GATE.AI",
                "AI",
            }


@settings(max_examples=100)
@given(fact_lists, st.sampled_from(Pathway), st.sampled_from(Laterality))
def test_evaluation_is_deterministic_and_order_independent(
    fs: list[Fact], pathway: Pathway, laterality: Laterality
) -> None:
    ctx = case(pathway=pathway, laterality=laterality)
    forward = [(f.requirement_id, f.status) for f in evaluate(POLICY, fs, ctx, Coverage())]
    backward = [(f.requirement_id, f.status) for f in evaluate(POLICY, fs[::-1], ctx, Coverage())]
    assert forward == backward


@settings(max_examples=150)
@given(fact_lists)
def test_supported_leaves_always_cite_evidence(fs: list[Fact]) -> None:
    for finding in evaluate(POLICY, fs, case(), Coverage()):
        if finding.status is Status.SUPPORTED and finding.calculation.get("kind") == "leaf":
            assert finding.supports
