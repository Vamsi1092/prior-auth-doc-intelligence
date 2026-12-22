"""The analysis graph (plan §5.1, §5.3). Nodes stay thin: each calls one service function.

One run is one LangGraph thread (`thread_id = run_id`). Nodes are idempotent because
LangGraph promises only at-least-once execution, and `await_review` calls `interrupt()` as
its first statement (CLAUDE.md rule 7).

A `finalize` resume continues to `finalize_report` (M6), which stores the original and
reviewed report snapshots and completes the run; a `cancel` resume goes to `terminate_run`.
"""

import uuid
from dataclasses import dataclass
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import RetryPolicy, interrupt
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from priorauth.config import Settings
from priorauth.domain.rules import evaluate
from priorauth.graph.state import (
    ComputedFinding,
    RunState,
    route_after_extract_documents,
    route_after_review,
    route_after_validate_case,
    route_after_validate_evidence,
)
from priorauth.llm.anthropic import is_transient_provider_error
from priorauth.llm.base import FactExtractor
from priorauth.services import policies, reports, runs
from priorauth.storage import LocalStorage

# Transient database errors only; deterministic errors are never retried (plan §5.8).
DB_RETRY = RetryPolicy(max_attempts=3, retry_on=OperationalError)
# finalize_report also writes files: transient file errors are retried too.
# Provider errors that survive the SDK's own retries get one more node attempt (plan §5.8):
# at most 2 x 3 = 6 HTTP attempts. The first policy whose retry_on matches applies.
PROVIDER_RETRY = RetryPolicy(
    max_attempts=2, backoff_factor=2.0, jitter=True, retry_on=is_transient_provider_error
)
FINALIZE_RETRY = RetryPolicy(max_attempts=3, retry_on=(OperationalError, OSError))


@dataclass(frozen=True)
class GraphDeps:
    session_factory: sessionmaker[Session]
    settings: Settings
    extractor: FactExtractor


def _run_id(state: RunState) -> uuid.UUID:
    return uuid.UUID(state["run_id"])


def build_graph(
    deps: GraphDeps, checkpointer: BaseCheckpointSaver[Any] | None
) -> CompiledStateGraph[RunState, None, RunState, RunState]:
    sf = deps.session_factory

    def validate_case(state: RunState) -> dict[str, Any]:
        errors = runs.validate_case(sf, deps.settings, _run_id(state))
        return {"errors": errors} if errors else {}

    def extract_documents(state: RunState) -> dict[str, Any]:
        readable, unreadable = runs.extract_documents(sf, _run_id(state))
        update: dict[str, Any] = {
            "readable_document_ids": readable,
            "unreadable_document_ids": unreadable,
        }
        if not readable:
            update["errors"] = [
                {
                    "stage": "extract_documents",
                    "code": "NO_READABLE_DOCUMENTS",
                    "detail": "None of the case's documents could be read.",
                }
            ]
        return update

    def extract_facts(state: RunState) -> dict[str, Any]:
        invalid = state.get("invalid_fact_ids") or []
        attempt = state.get("extraction_attempt", 0) + (1 if invalid else 0)
        runs.extract_facts(
            sf,
            deps.extractor,
            _run_id(state),
            readable_document_ids=state.get("readable_document_ids", []),
            attempt=attempt,
            invalid_fact_ids=invalid,
        )
        return {"extraction_attempt": attempt}

    def validate_evidence(state: RunState) -> dict[str, Any]:
        valid, invalid = runs.validate_evidence(sf, _run_id(state))
        return {"fact_ids": valid, "invalid_fact_ids": invalid}

    def evaluate_requirements(state: RunState) -> dict[str, Any]:
        inputs = runs.evaluation_inputs(sf, _run_id(state))
        findings: list[ComputedFinding] = [
            {
                "requirement_id": f.requirement_id,
                "status": f.status.value,
                "supports": list(f.supports),
                "contradicts": list(f.contradicts),
                "contextual": list(f.contextual),
                "explanation": f.explanation,
                "clarification_question": f.clarification_question,
                "calculation": f.calculation,
            }
            for f in evaluate(inputs.policy, inputs.facts, inputs.case, inputs.coverage)
        ]
        runs.end_evaluation(sf, _run_id(state), [f["status"] for f in findings])
        return {"findings": findings}

    def persist_findings(state: RunState) -> dict[str, Any]:
        runs.persist_findings(sf, _run_id(state), state.get("findings", []))
        return {}

    def await_review(state: RunState) -> dict[str, Any]:
        decision = interrupt(
            {
                "run_id": state["run_id"],
                "requirements": [f["requirement_id"] for f in state.get("findings", [])],
            }
        )
        return {"review": decision}

    def finalize_report(state: RunState) -> dict[str, Any]:
        review = state.get("review") or {}
        reports.finalize_run(
            sf,
            LocalStorage(deps.settings.storage_dir),
            _run_id(state),
            int(review.get("cutoff_seq", 0)),
        )
        return {}

    def terminate_run(state: RunState) -> dict[str, Any]:
        runs.terminate_run(sf, _run_id(state), state.get("errors", []), state.get("review"))
        return {}

    builder = StateGraph(RunState)
    builder.add_node("validate_case", validate_case, retry_policy=DB_RETRY)
    builder.add_node("extract_documents", extract_documents, retry_policy=DB_RETRY)
    builder.add_node("extract_facts", extract_facts, retry_policy=[PROVIDER_RETRY, DB_RETRY])
    builder.add_node("validate_evidence", validate_evidence, retry_policy=DB_RETRY)
    builder.add_node("evaluate_requirements", evaluate_requirements, retry_policy=DB_RETRY)
    builder.add_node("persist_findings", persist_findings, retry_policy=DB_RETRY)
    builder.add_node("await_review", await_review)
    builder.add_node("finalize_report", finalize_report, retry_policy=FINALIZE_RETRY)
    builder.add_node("terminate_run", terminate_run, retry_policy=DB_RETRY)

    builder.add_edge(START, "validate_case")
    builder.add_conditional_edges(
        "validate_case",
        route_after_validate_case,
        {"extract_documents": "extract_documents", "terminate_run": "terminate_run"},
    )
    builder.add_conditional_edges(
        "extract_documents",
        route_after_extract_documents,
        {"extract_facts": "extract_facts", "terminate_run": "terminate_run"},
    )
    builder.add_edge("extract_facts", "validate_evidence")
    builder.add_conditional_edges(
        "validate_evidence",
        route_after_validate_evidence,
        {"extract_facts": "extract_facts", "evaluate_requirements": "evaluate_requirements"},
    )
    builder.add_edge("evaluate_requirements", "persist_findings")
    builder.add_edge("persist_findings", "await_review")
    builder.add_conditional_edges(
        "await_review",
        route_after_review,
        {"finalize_report": "finalize_report", "terminate_run": "terminate_run"},
    )
    builder.add_edge("finalize_report", END)
    builder.add_edge("terminate_run", END)
    return builder.compile(checkpointer=checkpointer)


def initial_state(run_id: uuid.UUID, sf: sessionmaker[Session]) -> RunState:
    with sf() as session:
        run = runs.get_run(session, run_id)
        version_hash = policies.get_version(session, run.policy_version_id).config_hash
        manifest = [str(rd.document_id) for rd, _ in runs.get_manifest(session, run_id)]
        return {
            "run_id": str(run.id),
            "case_id": str(run.case_id),
            "policy_version_id": str(run.policy_version_id),
            "policy_config_hash": version_hash,
            "pipeline_version": run.pipeline_version,
            "execution_mode": run.execution_mode.value,
            "manifest_document_ids": manifest,
            "extraction_attempt": 0,
            "invalid_fact_ids": [],
            "errors": [],
        }
