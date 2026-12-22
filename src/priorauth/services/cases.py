"""Cases (FR-01, FR-02): create with validated inputs and a scope check; list and inspect."""

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from priorauth.db.models import AnalysisRun, Case, Document, PolicyVersion
from priorauth.domain.enums import (
    CaseLaterality,
    Pathway,
    Procedure,
    ProcessingStatus,
    ScopeStatus,
)
from priorauth.errors import AppError, ErrorCode


@dataclass(frozen=True)
class NewCase:
    synthetic_patient_ref: str
    procedure: Procedure
    laterality: CaseLaterality
    request_date: date
    selected_pathway: Pathway
    policy_version_id: uuid.UUID


def scope_for(version: PolicyVersion, pathway: Pathway) -> ScopeStatus:
    supported = set(version.scope.get("supported_pathways", []))
    return ScopeStatus.SUPPORTED if pathway.value in supported else ScopeStatus.UNSUPPORTED


def create_case(session: Session, data: NewCase) -> Case:
    version = session.get(PolicyVersion, data.policy_version_id)
    if version is None:
        raise AppError(
            ErrorCode.VALIDATION,
            "Unknown policy_version_id.",
            details={"field": "policy_version_id"},
        )
    case = Case(
        id=uuid.uuid4(),
        synthetic_patient_ref=data.synthetic_patient_ref,
        procedure=data.procedure,
        laterality=data.laterality,
        request_date=data.request_date,
        policy_version_id=version.id,
        selected_pathway=data.selected_pathway,
        scope_status=scope_for(version, data.selected_pathway),
    )
    session.add(case)
    session.commit()
    return case


def get_case(session: Session, case_id: uuid.UUID) -> Case:
    case = session.get(Case, case_id)
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "Case not found.")
    return case


def list_cases(session: Session, *, limit: int, offset: int) -> tuple[list[Case], int]:
    total = session.scalar(select(func.count()).select_from(Case)) or 0
    stmt = select(Case).order_by(Case.created_at.desc(), Case.id).limit(limit).offset(offset)
    return list(session.scalars(stmt)), total


def document_counts(session: Session, case_id: uuid.UUID) -> dict[str, int]:
    rows = session.execute(
        select(Document.processing_status, func.count())
        .where(Document.case_id == case_id)
        .group_by(Document.processing_status)
    ).all()
    by_status = dict(rows)
    return {
        "total": sum(by_status.values()),
        "processed": by_status.get(ProcessingStatus.PROCESSED, 0),
        "failed": by_status.get(ProcessingStatus.FAILED, 0),
    }


def document_counts_for(
    session: Session, case_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, int]]:
    """Document counts for many cases in one query (cases without documents map to zeros)."""
    result = {cid: {"total": 0, "processed": 0, "failed": 0} for cid in case_ids}
    if not case_ids:
        return result
    rows = session.execute(
        select(Document.case_id, Document.processing_status, func.count())
        .where(Document.case_id.in_(case_ids))
        .group_by(Document.case_id, Document.processing_status)
    ).all()
    for case_id, status, count in rows:
        counts = result[case_id]
        counts["total"] += count
        if status == ProcessingStatus.PROCESSED:
            counts["processed"] += count
        elif status == ProcessingStatus.FAILED:
            counts["failed"] += count
    return result


def latest_runs_for(session: Session, case_ids: list[uuid.UUID]) -> dict[uuid.UUID, AnalysisRun]:
    """The most recent run per case, in one query. Cases without runs are absent."""
    if not case_ids:
        return {}
    stmt = (
        select(AnalysisRun)
        .where(AnalysisRun.case_id.in_(case_ids))
        .order_by(AnalysisRun.case_id, AnalysisRun.created_at.desc(), AnalysisRun.id)
        .ext(distinct_on(AnalysisRun.case_id))
    )
    return {run.case_id: run for run in session.scalars(stmt)}
