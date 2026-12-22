"""Run reports (FR-26; plan §7 M4: JSON only, HTML and review snapshots arrive in M6).

`build_report` is a pure read: the same database content always yields the same report,
byte for byte, so its `content_sha256` can be recomputed and checked. There is no wall-clock
"generated_at" and every list is sorted by a stable key.

`load_run_view` and `evidence_items` are shared with the run-detail API route, so the API and
the report cite evidence the same way.
"""

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.orm import Session

from priorauth.db.models import (
    AnalysisRun,
    Document,
    DocumentSegment,
    ExtractedFact,
    FindingEvidence,
    FindingRow,
    RunDocument,
    RunEvent,
)
from priorauth.domain.enums import ProcessingStatus, ValidationStatus
from priorauth.services import policies, runs

REPORT_FORMAT_VERSION = "1"
DISCLAIMER = (
    "Synthetic data only. This report is a documentation completeness check against a "
    "configured policy version; it is not a coverage determination, an authorization "
    "decision or medical advice."
)
REVIEW_NOTE = (
    "Human review is not yet available (arrives in milestone M6); findings are unreviewed."
)

_RELATIONSHIP_ORDER = {"supports": 0, "contradicts": 1, "contextual": 2}


@dataclass(frozen=True)
class RunView:
    """Everything stored for one run, loaded once."""

    run: AnalysisRun
    events: list[RunEvent]
    manifest: list[tuple[RunDocument, Document]]
    facts: list[ExtractedFact]
    findings: list[tuple[FindingRow, list[FindingEvidence]]]
    pages: dict[uuid.UUID, int | None]  # segment id -> page number

    @property
    def facts_by_id(self) -> dict[uuid.UUID, ExtractedFact]:
        return {f.id: f for f in self.facts}

    @property
    def filenames(self) -> dict[uuid.UUID, str]:
        return {doc.id: doc.original_filename for _, doc in self.manifest}


def load_run_view(session: Session, run_id: uuid.UUID) -> RunView:
    run = runs.get_run(session, run_id)  # 404 when missing
    facts = runs.get_facts(session, run_id)
    return RunView(
        run=run,
        events=runs.get_events(session, run_id),
        manifest=runs.get_manifest(session, run_id),
        facts=facts,
        findings=runs.get_findings(session, run_id),
        pages=_segment_pages(session, [f.segment_id for f in facts if f.segment_id]),
    )


def _segment_pages(session: Session, segment_ids: list[uuid.UUID]) -> dict[uuid.UUID, int | None]:
    if not segment_ids:
        return {}
    rows = session.execute(
        select(DocumentSegment.id, DocumentSegment.page_number).where(
            DocumentSegment.id.in_(set(segment_ids))
        )
    )
    return dict(rows.all())  # not dict(rows): a Result has .keys() and looks like a mapping


def _ref_key(fact: ExtractedFact) -> tuple[Any, ...]:
    """Valid facts by their number (F2 before F10), then the rest in extraction order."""
    ref = fact.ref or ""
    number = int(ref[1:]) if ref[1:].isdigit() else 1 << 30
    return (fact.ref is None, number, fact.extraction_attempt, fact.item_index, str(fact.id))


def evidence_items(view: RunView, links: list[FindingEvidence]) -> list[dict[str, Any]]:
    """A finding's evidence links, resolved to quotes and locations, in a stable order."""
    facts = view.facts_by_id
    filenames = view.filenames
    items: list[dict[str, Any]] = []
    ordered = sorted(
        links,
        key=lambda link: (
            _RELATIONSHIP_ORDER.get(link.relationship.value, 9),
            _ref_key(facts[link.fact_id]) if link.fact_id in facts else (True,),
        ),
    )
    for link in ordered:
        fact = facts.get(link.fact_id)
        if fact is None:  # FK makes this impossible; skip rather than invent data
            continue
        items.append(
            {
                "fact_id": fact.id,
                "ref": fact.ref,
                "relationship": link.relationship.value,
                "quote": fact.quote,
                "document_id": fact.document_id,
                "filename": filenames.get(fact.document_id) if fact.document_id else None,
                "segment_id": fact.segment_id,
                "page_number": view.pages.get(fact.segment_id) if fact.segment_id else None,
                "char_start": fact.char_start,
                "char_end": fact.char_end,
            }
        )
    return items


# ------------------------------------------------------------------ the report


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _str(value: uuid.UUID | None) -> str | None:
    return str(value) if value else None


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def content_hash(report: dict[str, Any]) -> str:
    """sha256 of the canonical JSON of the report without its own hash field."""
    body = {k: v for k, v in report.items() if k != "content_sha256"}
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


def build_report(session: Session, run_id: uuid.UUID) -> dict[str, Any]:
    view = load_run_view(session, run_id)
    run = view.run
    version = policies.get_version(session, run.policy_version_id)
    facts_sorted = sorted(view.facts, key=_ref_key)

    invalid = [f for f in view.facts if f.validation_status is not ValidationStatus.VALID]
    invalid_by_status: dict[str, int] = {}
    for fact in invalid:
        key = fact.validation_status.value
        invalid_by_status[key] = invalid_by_status.get(key, 0) + 1
    stored = run.completeness or {}
    unreadable = [
        {
            "document_id": str(doc.id),
            "filename": doc.original_filename,
            "error_code": rd.error_code,
        }
        for rd, doc in view.manifest
        if rd.processing_status is not ProcessingStatus.PROCESSED
    ]

    findings: list[dict[str, Any]] = []
    for row, links in view.findings:
        evidence = evidence_items(view, links)
        findings.append(
            {
                "finding_id": str(row.id),
                "requirement_key": row.requirement_key,
                "status": row.status.value,
                "explanation": row.explanation,
                "clarification_question": row.clarification_question,
                "evidence": [
                    {"ref": e["ref"], "relationship": e["relationship"]} for e in evidence
                ],
                "calculation": row.calculation_details,
            }
        )

    report: dict[str, Any] = {
        "report_format_version": REPORT_FORMAT_VERSION,
        "disclaimer": DISCLAIMER,
        "case": {
            "case_id": str(run.case_id),
            "synthetic_patient_ref": run.case_snapshot.get("synthetic_patient_ref"),
            "snapshot": run.case_snapshot,
        },
        "policy": {
            "id": str(version.id),
            "payer": version.payer,
            "policy_number": version.policy_number,
            "version": version.version,
            "title": version.title,
            "mode": version.mode.value,
            "config_hash": version.config_hash,
        },
        "run": {
            "id": str(run.id),
            "status": run.status.value,
            "review_status": run.review_status.value,
            "execution_mode": run.execution_mode.value,
            "model_id": run.model_id,
            "prompt_version": run.prompt_version,
            "pipeline_version": run.pipeline_version,
            "config_hash": run.config_hash,
            "usage": run.usage or {},
            "created_at": _iso(run.created_at),
            "started_at": _iso(run.started_at),
            "completed_at": _iso(run.completed_at),
        },
        "inputs": [
            {
                "ordinal": rd.ordinal,
                "document_id": str(doc.id),
                "filename": doc.original_filename,
                "sha256": rd.sha256,
                "extraction_version": rd.extraction_version,
                "processing_status": rd.processing_status.value,
                "error_code": rd.error_code,
            }
            for rd, doc in view.manifest
        ],
        "completeness": {
            "documents_total": len(view.manifest),
            "documents_readable": len(view.manifest) - len(unreadable),
            "unreadable_documents": unreadable,
            "document_warnings": stored.get("document_warnings", []),
            "facts_total": len(view.facts),
            "facts_valid": len(view.facts) - len(invalid),
            "facts_invalid": len(invalid),
            "facts_invalid_by_status": dict(sorted(invalid_by_status.items())),
        },
        "facts": [
            {
                "fact_id": str(f.id),
                "ref": f.ref,
                "fact_type": f.fact_type.value,
                "quote": f.quote,
                "document_id": _str(f.document_id),
                "filename": view.filenames.get(f.document_id) if f.document_id else None,
                "segment_id": _str(f.segment_id),
                "page_number": view.pages.get(f.segment_id) if f.segment_id else None,
                "char_start": f.char_start,
                "char_end": f.char_end,
                "validation_status": f.validation_status.value,
                "quote_match": f.quote_match.value if f.quote_match else None,
                "validation_detail": f.validation_detail,
            }
            for f in facts_sorted
        ],
        "original_findings": findings,
        "reviewed_findings": None,
        "review_cutoff_seq": None,
        "review_note": REVIEW_NOTE,
        "clarification_questions": [
            {"requirement_key": f["requirement_key"], "question": f["clarification_question"]}
            for f in findings
            if f["clarification_question"]
        ],
    }
    # Round-trip so nested JSONB values are plain JSON (and the hash covers what is served).
    report = cast(dict[str, Any], json.loads(canonical_json(report)))
    report["content_sha256"] = content_hash(report)
    return report
