import uuid
from typing import Annotated

from fastapi import APIRouter, File, Query, UploadFile, status

from priorauth.api.deps import SessionDep, SettingsDep, StorageDep
from priorauth.api.schemas import (
    CaseCreate,
    CaseDetail,
    CaseList,
    CaseListItem,
    CaseOut,
    DocumentCounts,
    DocumentOut,
    LatestRunOut,
    PolicyVersionSummary,
    UploadOutcomeOut,
    UploadResponse,
)
from priorauth.db.models import Document
from priorauth.services import cases, documents, policies

router = APIRouter(prefix="/cases", tags=["cases"])


@router.post("", response_model=CaseOut, status_code=status.HTTP_201_CREATED)
def create_case(body: CaseCreate, session: SessionDep) -> CaseOut:
    case = cases.create_case(session, cases.NewCase(**body.model_dump()))
    return CaseOut.model_validate(case)


@router.get("", response_model=CaseList)
def list_cases(
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CaseList:
    items, total = cases.list_cases(session, limit=limit, offset=offset)
    ids = [c.id for c in items]
    counts = cases.document_counts_for(session, ids)
    latest = cases.latest_runs_for(session, ids)
    return CaseList(
        items=[
            CaseListItem(
                **CaseOut.model_validate(c).model_dump(),
                document_counts=DocumentCounts(**counts[c.id]),
                latest_run=LatestRunOut.model_validate(latest[c.id]) if c.id in latest else None,
            )
            for c in items
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{case_id}", response_model=CaseDetail)
def get_case(case_id: uuid.UUID, session: SessionDep) -> CaseDetail:
    case = cases.get_case(session, case_id)
    version = policies.get_version(session, case.policy_version_id)
    return CaseDetail(
        **CaseOut.model_validate(case).model_dump(),
        policy_version=PolicyVersionSummary.model_validate(version),
        document_counts=DocumentCounts(**cases.document_counts(session, case_id)),
    )


@router.post("/{case_id}/documents", response_model=UploadResponse)
async def upload_documents(
    case_id: uuid.UUID,
    files: Annotated[list[UploadFile], File(description="PDF or TXT files")],
    session: SessionDep,
    storage: StorageDep,
    settings: SettingsDep,
) -> UploadResponse:
    # Read at most one byte over the limit, so an oversized file is detected without
    # buffering all of it.
    cap = settings.max_file_mb * 1024 * 1024 + 1
    payload = [(f.filename or "unnamed", await f.read(cap)) for f in files]
    outcomes = documents.upload_documents(session, storage, settings, case_id, payload)
    return UploadResponse(outcomes=[UploadOutcomeOut.model_validate(o) for o in outcomes])


@router.get("/{case_id}/documents", response_model=list[DocumentOut])
def list_documents(case_id: uuid.UUID, session: SessionDep) -> list[Document]:
    return documents.list_documents(session, case_id)
