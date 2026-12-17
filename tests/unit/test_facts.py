import pytest
from pydantic import ValidationError

from priorauth.domain.enums import DurationUnit, FactType, Laterality, TemporalState
from priorauth.domain.facts import Duration, Fact, FactLLM


@pytest.mark.parametrize(
    ("value", "unit", "days"),
    [(28, DurationUnit.DAY, 28), (4, DurationUnit.WEEK, 28), (1, DurationUnit.MONTH, 28)],
)
def test_duration_converts_to_conservative_minimum_days(
    value: int, unit: DurationUnit, days: int
) -> None:
    assert Duration(value=value, unit=unit).min_days == days


def test_duration_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        Duration(value=0, unit=DurationUnit.WEEK)


def test_llm_fact_defaults_are_unknown_not_guessed() -> None:
    fact = FactLLM(
        fact_type=FactType.SYMPTOM,
        description="knee pain",
        segment_id="S-1",
        quote="knee pain",
    )
    assert fact.laterality is Laterality.UNKNOWN
    assert fact.temporal_state is TemporalState.UNKNOWN
    assert fact.negated is False
    assert fact.event_date is None
    assert fact.duration is None


def test_llm_fact_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        FactLLM.model_validate(
            {
                "fact_type": "symptom",
                "description": "x",
                "segment_id": "S-1",
                "quote": "x",
                "verdict": "supported",  # the model must never judge
            }
        )


def test_quote_cannot_be_empty() -> None:
    with pytest.raises(ValidationError):
        FactLLM(fact_type=FactType.SYMPTOM, description="x", segment_id="S-1", quote="")


def test_validated_fact_carries_ids() -> None:
    fact = Fact(
        fact_id="F1",
        document_id="D1",
        fact_type=FactType.SYMPTOM,
        description="x",
        segment_id="S-1",
        quote="x",
    )
    assert (fact.fact_id, fact.document_id) == ("F1", "D1")
