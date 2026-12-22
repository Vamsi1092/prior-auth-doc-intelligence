"""Aggregate counts for the dashboard (cheap SQL, no row loading)."""

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from priorauth.db.models import AnalysisRun, Case
from priorauth.domain.enums import RunReviewStatus, RunStatus


@dataclass(frozen=True)
class Stats:
    cases_total: int
    runs_total: int
    runs_by_status: dict[RunStatus, int]
    latest_run_by_status: dict[RunStatus, int]
    latest_run_by_review_status: dict[RunReviewStatus, int]
    cases_without_runs: int
    open_review_count: int


def get_stats(session: Session) -> Stats:
    cases_total = session.scalar(select(func.count()).select_from(Case)) or 0
    by_status = dict.fromkeys(RunStatus, 0)
    for status, n in session.execute(
        select(AnalysisRun.status, func.count()).group_by(AnalysisRun.status)
    ):
        by_status[status] = n

    latest = (
        select(AnalysisRun.status, AnalysisRun.review_status)
        .order_by(AnalysisRun.case_id, AnalysisRun.created_at.desc(), AnalysisRun.id)
        .ext(distinct_on(AnalysisRun.case_id))
        .subquery()
    )
    latest_status = dict.fromkeys(RunStatus, 0)
    latest_review = dict.fromkeys(RunReviewStatus, 0)
    for status, review, n in session.execute(
        select(latest.c.status, latest.c.review_status, func.count()).group_by(
            latest.c.status, latest.c.review_status
        )
    ):
        latest_status[RunStatus(status)] += n
        latest_review[RunReviewStatus(review)] += n
    with_runs = sum(latest_status.values())
    return Stats(
        cases_total=cases_total,
        runs_total=sum(by_status.values()),
        runs_by_status=by_status,
        latest_run_by_status=latest_status,
        latest_run_by_review_status=latest_review,
        cases_without_runs=max(cases_total - with_runs, 0),
        open_review_count=by_status[RunStatus.AWAITING_REVIEW],
    )
