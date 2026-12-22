"""Analysis runs and their reports (FR-12, FR-23, FR-26-FR-28; plan §3.2). Thin."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Query, Response, status

from priorauth.api.deps import SessionDep, SettingsDep, StorageDep
from priorauth.api.schemas import (
    EvidenceOut,
    FactOut,
    FindingOut,
    ManifestDocumentOut,
    ReportSnapshotOut,
    RunCreate,
    RunCreated,
    RunDetail,
    RunEventOut,
    RunList,
    RunListItem,
    RunSummary,
)
from priorauth.domain.enums import ReportFormat, ReportKind, RunReviewStatus, RunStatus
from priorauth.reports import render
from priorauth.services import reports, runs

router = APIRouter(tags=["runs"])


@router.post(
    "/cases/{case_id}/runs", response_model=RunCreated, status_code=status.HTTP_202_ACCEPTED
)
def start_run(
    case_id: uuid.UUID,
    session: SessionDep,
    settings: SettingsDep,
    body: Annotated[RunCreate | None, Body()] = None,
) -> RunCreated:
    key = body.idempotency_key if body else None
    result = runs.create_run(session, settings, case_id, idempotency_key=key)
    return RunCreated(
        run_id=result.run.id, job_id=result.job.id, status=result.run.status, created=result.created
    )


@router.get("/cases/{case_id}/runs", response_model=list[RunSummary])
def list_runs(case_id: uuid.UUID, session: SessionDep) -> list[RunSummary]:
    return [RunSummary.model_validate(r) for r in runs.list_runs(session, case_id)]


@router.get("/runs", response_model=RunList)
def list_all_runs(
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
    status: Annotated[RunStatus | None, Query()] = None,
    review_status: Annotated[RunReviewStatus | None, Query()] = None,
    case_id: Annotated[uuid.UUID | None, Query()] = None,
) -> RunList:
    rows, total = runs.list_all_runs(
        session,
        limit=limit,
        offset=offset,
        status=status,
        review_status=review_status,
        case_id=case_id,
    )
    return RunList(
        items=[
            RunListItem(
                **RunSummary.model_validate(run).model_dump(),
                synthetic_patient_ref=ref,
                model_id=run.model_id,
            )
            for run, ref in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/runs/{run_id}", response_model=RunDetail)
def get_run(run_id: uuid.UUID, session: SessionDep) -> RunDetail:
    view = render.load_run_view(session, run_id)
    summary = RunSummary.model_validate(view.run).model_dump()
    run = view.run
    return RunDetail(
        **summary,
        policy_version_id=run.policy_version_id,
        pipeline_version=run.pipeline_version,
        config_hash=run.config_hash,
        model_id=run.model_id,
        prompt_version=run.prompt_version,
        usage=run.usage or {},
        completeness=run.completeness or {},
        error_detail=run.error_detail,
        stages=[RunEventOut.model_validate(e) for e in view.events],
        manifest=[
            ManifestDocumentOut(
                document_id=doc.id,
                filename=doc.original_filename,
                sha256=rd.sha256,
                processing_status=rd.processing_status,
                error_code=rd.error_code,
                ordinal=rd.ordinal,
            )
            for rd, doc in view.manifest
        ],
        facts=[FactOut.model_validate(f) for f in view.facts],
        findings=[
            FindingOut(
                id=row.id,
                requirement_key=row.requirement_key,
                status=row.status,
                explanation=row.explanation,
                clarification_question=row.clarification_question,
                calculation_details=row.calculation_details,
                evidence=[
                    EvidenceOut.model_validate(e) for e in render.evidence_items(view, links)
                ],
            )
            for row, links in view.findings
        ],
    )


@router.get(
    "/runs/{run_id}/report",
    responses={200: {"content": {"application/json": {}, "text/html": {}}}},
)
def get_report(
    run_id: uuid.UUID,
    session: SessionDep,
    storage: StorageDep,
    format: Annotated[ReportFormat, Query()] = ReportFormat.JSON,
    cutoff: Annotated[int | None, Query(ge=0)] = None,
    kind: Annotated[ReportKind | None, Query()] = None,
) -> Response:
    """A stored snapshot when one matches (FR-27), otherwise a live rendering.

    Without parameters: the latest stored reviewed report, or a live draft as of the latest
    review action. With `cutoff`: the report as of that review `seq`; regenerating a stored
    report's cutoff reproduces its bytes.
    """
    runs.get_run(session, run_id)  # 404 when missing
    snapshot = reports.find_snapshot(session, run_id, format, kind=kind, cutoff_seq=cutoff)
    if snapshot is not None:
        data = reports.read_snapshot(storage, snapshot)
        headers = {"X-Report-Snapshot": str(snapshot.id), "X-Content-SHA256": snapshot.content_hash}
    else:
        live_kind: render.ReportKindName = "original" if kind is ReportKind.ORIGINAL else "draft"
        report = render.build_report(session, run_id, cutoff_seq=cutoff, kind=live_kind)
        data = render.report_bytes(report, format.value)
        headers = {"X-Content-SHA256": render.sha256_hex(data)}
    media = "application/json" if format is ReportFormat.JSON else "text/html; charset=utf-8"
    return Response(content=data, media_type=media, headers=headers)


@router.get("/runs/{run_id}/reports", response_model=list[ReportSnapshotOut])
def list_reports(run_id: uuid.UUID, session: SessionDep) -> list[ReportSnapshotOut]:
    return [ReportSnapshotOut.model_validate(s) for s in reports.list_snapshots(session, run_id)]
