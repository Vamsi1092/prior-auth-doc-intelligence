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


# ---------------------------------------------------------------- application vocabularies


class Procedure(StrEnum):
    KNEE_MRI = "knee_mri"


class CaseLaterality(StrEnum):
    """The side on the order. Unlike a fact's laterality, an order always states it."""

    LEFT = "left"
    RIGHT = "right"
    BILATERAL = "bilateral"


class ScopeStatus(StrEnum):
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"


class PolicyMode(StrEnum):
    FICTIONAL_DEMO = "fictional_demo"
    REAL_MAPPING = "real_mapping"


class PolicyReviewStatus(StrEnum):
    PROPOSED = "proposed"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


class NodeType(StrEnum):
    ALL = "all"
    ANY = "any"
    APPLICABILITY = "applicability"
    PREDICATE = "predicate"


class ProcessingStatus(StrEnum):
    PENDING = "pending"
    PROCESSED = "processed"
    FAILED = "failed"


class DocumentErrorCode(StrEnum):
    FILE_UNSUPPORTED = "FILE_UNSUPPORTED"
    FILE_ENCRYPTED = "FILE_ENCRYPTED"
    FILE_CORRUPT = "FILE_CORRUPT"
    FILE_IMAGE_ONLY = "FILE_IMAGE_ONLY"
    FILE_EMPTY = "FILE_EMPTY"
    LIMIT_EXCEEDED = "LIMIT_EXCEEDED"


# ---------------------------------------------------------------- runs (M4, plan §4.6)


class ExecutionMode(StrEnum):
    DEMO = "demo"
    LLM = "llm"


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_REVIEW = "awaiting_review"
    FINALIZING = "finalizing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


ACTIVE_RUN_STATUSES = (RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.FINALIZING)


class RunReviewStatus(StrEnum):
    UNREVIEWED = "unreviewed"
    IN_PROGRESS = "in_progress"
    REVIEWED_WITH_OPEN_ITEMS = "reviewed_with_open_items"
    REVIEWED = "reviewed"


class RunStage(StrEnum):
    """One value per graph node name (plan §5.1)."""

    VALIDATE_CASE = "validate_case"
    EXTRACT_DOCUMENTS = "extract_documents"
    EXTRACT_FACTS = "extract_facts"
    VALIDATE_EVIDENCE = "validate_evidence"
    EVALUATE_REQUIREMENTS = "evaluate_requirements"
    PERSIST_FINDINGS = "persist_findings"
    AWAIT_REVIEW = "await_review"
    FINALIZE_REPORT = "finalize_report"
    TERMINATE_RUN = "terminate_run"


class RunErrorCode(StrEnum):
    """Stable codes stored on a failed run (plan §3.5)."""

    SCOPE_UNSUPPORTED = "SCOPE_UNSUPPORTED"
    POLICY_UNCONFIRMED = "POLICY_UNCONFIRMED"
    LIMIT_EXCEEDED = "LIMIT_EXCEEDED"
    NO_READABLE_DOCUMENTS = "NO_READABLE_DOCUMENTS"
    DEMO_UNSUPPORTED = "DEMO_UNSUPPORTED"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    PROVIDER_REFUSED = "PROVIDER_REFUSED"
    EXTRACTION_INVALID = "EXTRACTION_INVALID"
    CHECKPOINT_INCOMPATIBLE = "CHECKPOINT_INCOMPATIBLE"
    RESUME_INCOMPATIBLE = "RESUME_INCOMPATIBLE"
    RECOVERY_EXHAUSTED = "RECOVERY_EXHAUSTED"
    INTERNAL = "INTERNAL"


class ValidationStatus(StrEnum):
    PENDING = "pending"
    VALID = "valid"
    INVALID_REFERENCE = "invalid_reference"
    QUOTE_NOT_FOUND = "quote_not_found"
    INVALID_VALUE = "invalid_value"


class QuoteMatch(StrEnum):
    EXACT = "exact"
    FUZZY = "fuzzy"


class EvidenceRelationship(StrEnum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    CONTEXTUAL = "contextual"


class JobAction(StrEnum):
    START = "start"
    RESUME = "resume"
    RECOVER = "recover"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


ACTIVE_JOB_STATUSES = (JobStatus.QUEUED, JobStatus.RUNNING)


class RunEventType(StrEnum):
    STAGE_STARTED = "stage_started"
    STAGE_COMPLETED = "stage_completed"
    RETRY = "retry"
    LLM_CALL = "llm_call"
    WARNING = "warning"
    ERROR = "error"


# ---------------------------------------------------------------- review and reports (M6)


class ReviewAction(StrEnum):
    CONFIRM = "confirm"
    OVERRIDE = "override"
    FOLLOW_UP = "follow_up"


class ReportKind(StrEnum):
    """A stored snapshot: the machine findings only, or the findings after human review."""

    ORIGINAL = "original"
    REVIEWED = "reviewed"


class ReportFormat(StrEnum):
    JSON = "json"
    HTML = "html"
