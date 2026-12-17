"""Fact schemas.

`FactLLM` is the extraction contract: what the model returns. It reads; it never judges, so
there is no status, score or verdict field, and unknown fields are rejected. Values the text
does not state stay `unknown` or `None`.

`Fact` is the validated form the rule engine consumes, after the evidence validator (M4) has
checked the segment reference and located the quote.
"""

from datetime import date
from typing import Final

from pydantic import BaseModel, ConfigDict, Field

from priorauth.domain.enums import (
    DurationUnit,
    FactType,
    ImagingModality,
    Laterality,
    TemporalState,
    TreatmentKind,
    TreatmentResponse,
)

# Conservative minimum day counts. A month is counted as 28 days so that "1 month" can never
# pass a threshold that a strict reading of the month would fail.
_MIN_DAYS_PER_UNIT: Final = {DurationUnit.DAY: 1, DurationUnit.WEEK: 7, DurationUnit.MONTH: 28}


class Duration(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    value: int = Field(gt=0)
    unit: DurationUnit

    @property
    def min_days(self) -> int:
        return self.value * _MIN_DAYS_PER_UNIT[self.unit]


class FactLLM(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    fact_type: FactType
    description: str = Field(min_length=1)
    body_site: str | None = None
    treatment_kind: TreatmentKind | None = None
    imaging_modality: ImagingModality | None = None
    response: TreatmentResponse | None = None
    laterality: Laterality = Laterality.UNKNOWN
    negated: bool = False
    temporal_state: TemporalState = TemporalState.UNKNOWN
    date_text: str | None = None
    event_date: date | None = None
    duration_text: str | None = None
    duration: Duration | None = None
    segment_id: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    ambiguity_note: str | None = None


class Fact(FactLLM):
    """A fact whose citation has been validated. Only these reach the rule engine."""

    fact_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
