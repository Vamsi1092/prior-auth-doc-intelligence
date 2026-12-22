"""Graph state and routing (plan §5.2, §5.4).

The state holds IDs and compact computed results, never document text. The application
tables stay canonical; the checkpoint only says where a run is and what comes next.
Routing functions are pure so they can be tested without building a graph.
"""

import operator
from typing import Annotated, Any, Literal, TypedDict

MAX_REEXTRACTIONS = 1


class StageError(TypedDict):
    stage: str
    code: str  # a RunErrorCode value
    detail: str  # sanitized; never document text


class ComputedFinding(TypedDict):
    requirement_id: str  # the policy node key, e.g. "NI.2"
    status: str
    supports: list[str]  # fact refs, e.g. "F3"
    contradicts: list[str]
    contextual: list[str]
    explanation: str
    clarification_question: str | None
    calculation: dict[str, Any]


class RunState(TypedDict, total=False):
    run_id: str
    case_id: str
    policy_version_id: str
    policy_config_hash: str
    pipeline_version: str
    execution_mode: Literal["demo", "llm"]
    manifest_document_ids: list[str]
    readable_document_ids: list[str]
    unreadable_document_ids: list[str]
    extraction_attempt: int  # bounds the re-extraction loop
    invalid_fact_ids: list[str]  # feedback for the retry; text is re-read from the DB
    fact_ids: list[str]  # validated facts only
    findings: list[ComputedFinding]
    review: dict[str, Any] | None  # resume payload: intent, cutoff_seq, requested_by
    errors: Annotated[list[StageError], operator.add]


def route_after_validate_case(state: RunState) -> str:
    return "terminate_run" if state.get("errors") else "extract_documents"


def route_after_extract_documents(state: RunState) -> str:
    if state.get("errors") or not state.get("readable_document_ids"):
        return "terminate_run"
    return "extract_facts"


def route_after_validate_evidence(state: RunState) -> str:
    retry = (
        bool(state.get("invalid_fact_ids"))
        and state.get("extraction_attempt", 0) < MAX_REEXTRACTIONS
    )
    return "extract_facts" if retry else "evaluate_requirements"


def route_after_review(state: RunState) -> str:
    intent = (state.get("review") or {}).get("intent")
    return "finalize_report" if intent == "finalize" else "terminate_run"
