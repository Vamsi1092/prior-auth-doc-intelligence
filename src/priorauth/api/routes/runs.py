"""Analysis runs (FR-12, FR-23, FR-26, FR-28; plan §3.2). Thin: services do the work."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body, status

from priorauth.api.deps import SessionDep, SettingsDep
from priorauth.api.schemas import (
    EvidenceOut,
    FactOut,
    FindingOut,
    ManifestDocumentOut,
    RunCreate,
    RunCreated,
    RunDetail,
    RunEventOut,
    RunSummary,
)
from priorauth.reports import render
from priorauth.services import runs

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


@router.get("/runs/{run_id}/report")
def get_report(run_id: uuid.UUID, session: SessionDep) -> dict[str, Any]:
    return render.build_report(session, run_id)
