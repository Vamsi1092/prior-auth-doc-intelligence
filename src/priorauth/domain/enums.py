"""Closed vocabularies shared by facts, policies and findings."""

from enum import StrEnum


class Status(StrEnum):
    """Finding status (PRD "Evidence status semantics")."""

    SUPPORTED = "supported"
    INSUFFICIENT = "insufficient"
    NOT_FOUND = "not_found"
    CONFLICTING = "conflicting"
    NEEDS_REVIEW = "needs_review"
    NOT_APPLICABLE = "not_applicable"


class FactType(StrEnum):
    SYMPTOM = "symptom"
    CONSERVATIVE_TREATMENT = "conservative_treatment"
    TREATMENT_RESPONSE = "treatment_response"
    IMAGING_STUDY = "imaging_study"
    PHYSICAL_EXAM_FINDING = "physical_exam_finding"
    INJURY_EVENT = "injury_event"
    ORDER_DETAIL = "order_detail"
    OTHER_RELEVANT = "other_relevant"


class Laterality(StrEnum):
    LEFT = "left"
    RIGHT = "right"
    BILATERAL = "bilateral"
    UNKNOWN = "unknown"


class TemporalState(StrEnum):
    PLANNED = "planned"
    ONGOING = "ongoing"
    COMPLETED = "completed"
    HISTORICAL = "historical"
    UNKNOWN = "unknown"


class TreatmentResponse(StrEnum):
    IMPROVED = "improved"
    NO_IMPROVEMENT = "no_improvement"
    WORSENED = "worsened"
    UNKNOWN = "unknown"


class TreatmentKind(StrEnum):
    PHYSICAL_THERAPY = "physical_therapy"
    HOME_EXERCISE = "home_exercise"
    MEDICATION = "medication"
    INJECTION = "injection"
    ACTIVITY_MODIFICATION = "activity_modification"
    BRACING = "bracing"
    OTHER = "other"


class ImagingModality(StrEnum):
    XRAY = "xray"
    MRI = "mri"
    CT = "ct"
    ULTRASOUND = "ultrasound"
    OTHER = "other"


class DurationUnit(StrEnum):
    DAY = "day"
    WEEK = "week"
    MONTH = "month"


class Pathway(StrEnum):
    NON_INJURY_PERSISTENT_PAIN = "non_injury_persistent_pain"
    ACUTE_INJURY = "acute_injury"
