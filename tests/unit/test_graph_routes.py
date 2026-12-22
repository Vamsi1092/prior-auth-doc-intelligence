"""Routing functions are pure: tested without building a graph (plan §5.4)."""

from priorauth.graph.state import (
    MAX_REEXTRACTIONS,
    RunState,
    route_after_extract_documents,
    route_after_review,
    route_after_validate_case,
    route_after_validate_evidence,
)

ERROR = {"stage": "validate_case", "code": "SCOPE_UNSUPPORTED", "detail": "x"}


def test_validate_case_routes_errors_to_terminate() -> None:
    assert route_after_validate_case({}) == "extract_documents"
    assert route_after_validate_case({"errors": [ERROR]}) == "terminate_run"  # type: ignore[list-item]


def test_extract_documents_needs_a_readable_document() -> None:
    assert route_after_extract_documents({"readable_document_ids": ["d1"]}) == "extract_facts"
    assert route_after_extract_documents({"readable_document_ids": []}) == "terminate_run"
    assert route_after_extract_documents({}) == "terminate_run"


def test_validate_evidence_retries_at_most_once() -> None:
    first: RunState = {"invalid_fact_ids": ["f1"], "extraction_attempt": 0}
    assert route_after_validate_evidence(first) == "extract_facts"
    spent: RunState = {"invalid_fact_ids": ["f1"], "extraction_attempt": MAX_REEXTRACTIONS}
    assert route_after_validate_evidence(spent) == "evaluate_requirements"
    clean: RunState = {"invalid_fact_ids": [], "extraction_attempt": 0}
    assert route_after_validate_evidence(clean) == "evaluate_requirements"


def test_review_routes_only_an_explicit_finalize_to_the_report() -> None:
    assert route_after_review({"review": {"intent": "finalize"}}) == "finalize_report"
    assert route_after_review({"review": {"intent": "cancel"}}) == "terminate_run"
    assert route_after_review({"review": None}) == "terminate_run"
    assert route_after_review({}) == "terminate_run"
