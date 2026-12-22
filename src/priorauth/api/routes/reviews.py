"""Human review (FR-21, FR-22, FR-24, FR-25; plan §5.10). Thin: services do the work."""

import uuid

from fastapi import APIRouter, Response, status

from priorauth.api.deps import SessionDep
from priorauth.api.schemas import (
    EffectiveFindingOut,
    ResumeAccepted,
    ResumeCreate,
    ReviewActionOut,
    ReviewCreate,
    RunReviewOut,
)
from priorauth.domain.review import is_leaf_finding
from priorauth.services import reviews, runs

router = APIRouter(tags=["reviews"])


@router.post(
    "/findings/{finding_id}/reviews",
    response_model=ReviewActionOut,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Duplicate event_key: the original action"}},
)
def create_review(
    finding_id: uuid.UUID, body: ReviewCreate, session: SessionDep, response: Response
) -> ReviewActionOut:
    result = reviews.record_action(
        session,
        finding_id,
        reviews.NewReviewAction(
            reviewer_ref=body.reviewer_ref,
            action=body.action,
            event_key=body.event_key,
            new_status=body.new_status,
            reason=body.reason,
        ),
    )
    if not result.created:
        response.status_code = status.HTTP_200_OK
    return ReviewActionOut.model_validate(result.action)


@router.get("/runs/{run_id}/reviews", response_model=RunReviewOut)
def list_reviews(run_id: uuid.UUID, session: SessionDep) -> RunReviewOut:
    run = runs.get_run(session, run_id)
    cutoff = reviews.current_cutoff(session, run_id)
    actions = reviews.list_actions(session, run_id)
    effective = reviews.effective(session, run_id, cutoff)
    ordered = [row for row, _ in runs.get_findings(session, run_id)]  # policy order
    keys = {row.id: row.requirement_key for row in ordered}
    leaves = {row.id for row in ordered if is_leaf_finding(row.calculation_details)}
    items = [effective[row.id] for row in ordered]
    return RunReviewOut(
        run_id=run.id,
        run_status=run.status,
        review_status=run.review_status,
        cutoff_seq=cutoff,
        actions=[ReviewActionOut.model_validate(a) for a in actions],
        findings=[
            EffectiveFindingOut(
                finding_id=e.finding_id,
                requirement_key=keys[e.finding_id],
                original_status=e.original_status,
                effective_status=e.effective_status,
                review_marker=e.marker,
                latest_action_seq=e.latest.seq if e.latest else None,
                open_follow_up=e.open_follow_up,
                open_item=e.open_item and e.finding_id in leaves,
            )
            for e in items
        ],
        open_items=[keys[e.finding_id] for e in items if e.open_item and e.finding_id in leaves],
    )


@router.post(
    "/runs/{run_id}/resume",
    response_model=ResumeAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
def resume_run(run_id: uuid.UUID, body: ResumeCreate, session: SessionDep) -> ResumeAccepted:
    queued = reviews.request_resume(
        session,
        run_id,
        reviews.ResumeRequest(
            intent=body.intent,
            idempotency_key=body.idempotency_key,
            requested_by=body.requested_by,
        ),
    )
    payload = queued.job.payload or {}
    return ResumeAccepted(
        run_id=run_id,
        job_id=queued.job.id,
        intent=str(payload.get("intent", body.intent)),
        cutoff_seq=int(payload.get("cutoff_seq", 0)),
        created=queued.created,
    )
