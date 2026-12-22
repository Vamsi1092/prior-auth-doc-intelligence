"""`GET /stats`: exact aggregate counts for the dashboard."""

from fastapi import APIRouter

from priorauth.api.deps import SessionDep
from priorauth.api.schemas import StatsOut
from priorauth.services import stats

router = APIRouter(tags=["stats"])


@router.get("/stats", response_model=StatsOut)
def get_stats(session: SessionDep) -> StatsOut:
    s = stats.get_stats(session)
    return StatsOut(
        cases_total=s.cases_total,
        runs_total=s.runs_total,
        runs_by_status=s.runs_by_status,
        latest_run_by_status=s.latest_run_by_status,
        latest_run_by_review_status=s.latest_run_by_review_status,
        cases_without_runs=s.cases_without_runs,
        open_review_count=s.open_review_count,
    )
