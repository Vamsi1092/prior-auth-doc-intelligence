from datetime import timedelta

import pytest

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
from priorauth.domain.rules import (
    CaseContext,
    Coverage,
    Finding,
    combine_all,
    combine_any,
    evaluate,
)
from tests.builders import REQUEST_DATE, case, demo_policy, fact

S = Status
T = TemporalState
POLICY = demo_policy()


def run(
    facts: list[Fact],
    case_ctx: CaseContext | None = None,
    coverage: Coverage | None = None,
) -> dict[str, Finding]:
    findings = evaluate(POLICY, facts, case_ctx or case(), coverage or Coverage())
    return {f.requirement_id: f for f in findings}


def symptom(**kw: object) -> Fact:
    kw.setdefault("laterality", Laterality.LEFT)
    kw.setdefault("temporal_state", T.ONGOING)
    return fact(FactType.SYMPTOM, **kw)


def treatment(**kw: object) -> Fact:
    kw.setdefault("temporal_state", T.COMPLETED)
    return fact(FactType.CONSERVATIVE_TREATMENT, body_site=None, **kw)


def xray(days_before: int | None, **kw: object) -> Fact:
    kw.setdefault("laterality", Laterality.LEFT)
    kw.setdefault("temporal_state", T.COMPLETED)
    if days_before is not None:
        kw["event_date"] = REQUEST_DATE - timedelta(days=days_before)
        kw.setdefault("date_text", kw["event_date"].isoformat())  # type: ignore[attr-defined]
    return fact(FactType.IMAGING_STUDY, imaging_modality=ImagingModality.XRAY, **kw)


def weeks(n: int) -> Duration:
    return Duration(value=n, unit=DurationUnit.WEEK)


# ------------------------------------------------------------------ the PRD example table


def test_prd_example_table_is_reproduced_exactly() -> None:
    f1 = symptom(fact_id="F1", description="ongoing left knee discomfort")
    f2 = treatment(fact_id="F2", description="exercises were undertaken")
    f3 = fact(
        FactType.PHYSICAL_EXAM_FINDING,
        fact_id="F3",
        laterality=Laterality.RIGHT,
        temporal_state=T.ONGOING,
        description="right knee tenderness",
    )
    f4 = xray(30, fact_id="F4")

    result = run([f1, f2, f3, f4])

    assert result["NI.1"].status is S.SUPPORTED  # Persistent symptoms
    assert result["NI.2"].status is S.INSUFFICIENT  # Treatment >= 4 weeks: no duration given
    assert result["NI.3"].status is S.NOT_FOUND  # Treatment response
    assert result["NI.5"].status is S.CONFLICTING  # Order left, a note discusses the right knee
    assert result["NI.1"].supports == ("F1",)
    assert result["NI.5"].contradicts == ("F3",)
    assert set(result["NI.5"].supports) == {"F1", "F4"}


def test_every_node_gets_a_finding_in_tree_order() -> None:
    assert list(run([])) == [
        "ROOT",
        "GATE.NI",
        "NI",
        "NI.1",
        "NI.2",
        "NI.3",
        "NI.4",
        "NI.5",
        "GATE.AI",
        "AI",
        "AI.1",
    ]


def test_every_finding_carries_calculation_details() -> None:
    for finding in run([symptom(), treatment(duration=weeks(6)), xray(10)]).values():
        assert finding.calculation, finding.requirement_id
        assert "rule" in finding.calculation


# ------------------------------------------------------------------ fact_present (NI.1, NI.3)


def test_negated_symptom_is_not_positive_evidence() -> None:
    finding = run([symptom(negated=True, description="denies knee pain")])["NI.1"]
    assert finding.status is S.INSUFFICIENT
    assert finding.supports == ()


@pytest.mark.parametrize("state", [T.PLANNED, T.HISTORICAL, T.COMPLETED])
def test_symptom_not_ongoing_is_insufficient(state: TemporalState) -> None:
    assert run([symptom(temporal_state=state)])["NI.1"].status is S.INSUFFICIENT


def test_symptom_with_unknown_temporal_state_needs_review() -> None:
    assert run([symptom(temporal_state=T.UNKNOWN)])["NI.1"].status is S.NEEDS_REVIEW


def test_ambiguous_fact_outranks_unmet_fact() -> None:
    facts = [symptom(temporal_state=T.UNKNOWN), symptom(temporal_state=T.HISTORICAL)]
    assert run(facts)["NI.1"].status is S.NEEDS_REVIEW


def test_symptom_at_other_body_site_is_not_found() -> None:
    assert run([symptom(body_site="shoulder")])["NI.1"].status is S.NOT_FOUND


def test_body_site_matching_ignores_case_and_spacing() -> None:
    assert run([symptom(body_site=" Knee ")])["NI.1"].status is S.SUPPORTED


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (TreatmentResponse.NO_IMPROVEMENT, S.SUPPORTED),
        (TreatmentResponse.IMPROVED, S.SUPPORTED),
        (TreatmentResponse.UNKNOWN, S.NEEDS_REVIEW),
        (None, S.NEEDS_REVIEW),
    ],
)
def test_treatment_response_must_be_known(
    response: TreatmentResponse | None, expected: Status
) -> None:
    f = fact(FactType.TREATMENT_RESPONSE, response=response, temporal_state=T.COMPLETED)
    assert run([f])["NI.3"].status is expected


# ------------------------------------------------------------------ explicit duration (NI.2)


@pytest.mark.parametrize(
    "duration",
    [
        weeks(4),
        weeks(6),
        Duration(value=28, unit=DurationUnit.DAY),
        Duration(value=1, unit=DurationUnit.MONTH),
    ],
)
def test_explicit_duration_at_threshold_or_above_is_supported(duration: Duration) -> None:
    finding = run([treatment(duration=duration, duration_text="x")])["NI.2"]
    assert finding.status is S.SUPPORTED
    assert finding.calculation["facts"][0]["duration_days"] >= 28


def test_explicit_duration_below_threshold_is_insufficient() -> None:
    finding = run([treatment(duration=weeks(3), duration_text="3 weeks")])["NI.2"]
    assert finding.status is S.INSUFFICIENT
    detail = finding.calculation["facts"][0]
    assert (detail["duration_days"], detail["min_days"]) == (21, 28)


def test_vague_duration_text_without_value_is_insufficient() -> None:
    f = treatment(duration_text="several weeks", description="PT for several weeks")
    assert run([f])["NI.2"].status is S.INSUFFICIENT


def test_durations_are_never_summed_across_facts() -> None:
    facts = [treatment(duration=weeks(2)), treatment(duration=weeks(2))]
    assert run(facts)["NI.2"].status is S.INSUFFICIENT


def test_planned_treatment_is_insufficient_even_with_duration() -> None:
    f = treatment(temporal_state=T.PLANNED, duration=weeks(6))
    assert run([f])["NI.2"].status is S.INSUFFICIENT


def test_treatment_with_unknown_temporal_state_needs_review() -> None:
    f = treatment(temporal_state=T.UNKNOWN, duration=weeks(6))
    assert run([f])["NI.2"].status is S.NEEDS_REVIEW


def test_insufficient_explanation_names_fact_and_reason() -> None:
    finding = run([treatment(fact_id="F9")])["NI.2"]
    assert "F9" in finding.explanation
    assert "no explicit duration" in finding.explanation
    assert finding.clarification_question is not None


# ------------------------------------------------------------------ dated event window (NI.4)


@pytest.mark.parametrize("days", [0, 30, 60])
def test_xray_inside_window_is_supported(days: int) -> None:
    finding = run([xray(days)])["NI.4"]
    assert finding.status is S.SUPPORTED
    assert finding.calculation["facts"][0]["days_before_request"] == days


def test_xray_older_than_window_is_insufficient() -> None:
    assert run([xray(61)])["NI.4"].status is S.INSUFFICIENT


def test_xray_after_request_date_is_insufficient() -> None:
    assert run([xray(-1)])["NI.4"].status is S.INSUFFICIENT


def test_undated_xray_is_insufficient() -> None:
    assert run([xray(None)])["NI.4"].status is S.INSUFFICIENT


def test_ambiguous_date_never_passes_threshold() -> None:
    finding = run([xray(None, date_text="early autumn")])["NI.4"]
    assert finding.status is S.NEEDS_REVIEW
    assert finding.supports == ()


def test_planned_xray_is_insufficient() -> None:
    assert run([xray(10, temporal_state=T.PLANNED)])["NI.4"].status is S.INSUFFICIENT


def test_other_modality_is_not_found() -> None:
    f = xray(10).model_copy(update={"imaging_modality": ImagingModality.MRI})
    assert run([f])["NI.4"].status is S.NOT_FOUND


# ------------------------------------------------------------------ laterality (NI.5)


def test_all_facts_on_ordered_side_is_supported() -> None:
    assert run([symptom(), xray(5)])["NI.5"].status is S.SUPPORTED


def test_only_opposite_side_is_conflicting() -> None:
    assert run([symptom(laterality=Laterality.RIGHT)])["NI.5"].status is S.CONFLICTING


def test_unknown_order_side_needs_review() -> None:
    finding = run([symptom()], case(laterality=Laterality.UNKNOWN))["NI.5"]
    assert finding.status is S.NEEDS_REVIEW


def test_facts_without_a_side_are_insufficient() -> None:
    assert run([symptom(laterality=Laterality.UNKNOWN)])["NI.5"].status is S.INSUFFICIENT


def test_negated_opposite_side_does_not_conflict() -> None:
    facts = [symptom(), symptom(laterality=Laterality.RIGHT, negated=True)]
    assert run(facts)["NI.5"].status is S.SUPPORTED


# ------------------------------------------------------------------ applicability gates (FR-09)


def test_unknown_pathway_makes_gates_and_subtrees_need_review() -> None:
    result = run([symptom()], case(pathway=None))
    for node in ["GATE.NI", "NI", "NI.1", "NI.5", "GATE.AI", "AI", "AI.1", "ROOT"]:
        assert result[node].status is S.NEEDS_REVIEW, node


def test_confirmed_inactive_branch_is_not_applicable() -> None:
    result = run([symptom()])
    for node in ["GATE.AI", "AI", "AI.1"]:
        assert result[node].status is S.NOT_APPLICABLE, node


def test_other_pathway_selected_makes_non_injury_branch_not_applicable() -> None:
    result = run([], case(pathway=Pathway.ACUTE_INJURY))
    assert result["NI.1"].status is S.NOT_APPLICABLE
    assert result["AI.1"].status is S.NOT_FOUND


def test_root_ignores_inactive_branch() -> None:
    facts = [
        symptom(),
        treatment(duration=weeks(6)),
        fact(FactType.TREATMENT_RESPONSE, response=TreatmentResponse.NO_IMPROVEMENT),
        xray(20),
    ]
    result = run(facts)
    assert result["NI"].status is S.SUPPORTED
    assert result["ROOT"].status is S.SUPPORTED


# ------------------------------------------------------------------ coverage rule (FR-19)


def test_unreadable_document_turns_gaps_into_needs_review_and_is_named() -> None:
    coverage = Coverage(unreadable_documents=("scan_2.pdf",))
    result = run([symptom(), treatment()], coverage=coverage)

    assert result["NI.3"].status is S.NEEDS_REVIEW  # would be not_found
    assert result["NI.2"].status is S.NEEDS_REVIEW  # would be insufficient
    assert result["NI.1"].status is S.SUPPORTED  # never changed
    assert "scan_2.pdf" in result["NI.3"].explanation
    assert result["NI.3"].calculation["coverage"]["original_status"] == "not_found"


# ------------------------------------------------------------------ group precedence (§5.7)


@pytest.mark.parametrize(
    ("children", "expected"),
    [
        ([S.SUPPORTED, S.SUPPORTED], S.SUPPORTED),
        ([S.SUPPORTED, S.NOT_APPLICABLE], S.SUPPORTED),
        ([S.NOT_APPLICABLE, S.NOT_APPLICABLE], S.NOT_APPLICABLE),
        ([S.INSUFFICIENT, S.NOT_FOUND, S.NEEDS_REVIEW, S.CONFLICTING], S.CONFLICTING),
        ([S.INSUFFICIENT, S.NOT_FOUND, S.NEEDS_REVIEW], S.NEEDS_REVIEW),
        ([S.INSUFFICIENT, S.NOT_FOUND], S.NOT_FOUND),
        ([S.SUPPORTED, S.INSUFFICIENT], S.INSUFFICIENT),
    ],
)
def test_all_group_precedence(children: list[Status], expected: Status) -> None:
    assert combine_all(children) is expected


@pytest.mark.parametrize(
    ("children", "expected"),
    [
        ([S.SUPPORTED, S.CONFLICTING], S.SUPPORTED),
        ([S.NOT_APPLICABLE, S.NOT_APPLICABLE], S.NOT_APPLICABLE),
        ([S.CONFLICTING, S.NEEDS_REVIEW, S.INSUFFICIENT, S.NOT_FOUND], S.NEEDS_REVIEW),
        ([S.CONFLICTING, S.INSUFFICIENT, S.NOT_FOUND], S.CONFLICTING),
        ([S.INSUFFICIENT, S.NOT_FOUND], S.INSUFFICIENT),
        ([S.NOT_FOUND, S.NOT_APPLICABLE], S.NOT_FOUND),
    ],
)
def test_any_group_precedence(children: list[Status], expected: Status) -> None:
    assert combine_any(children) is expected
