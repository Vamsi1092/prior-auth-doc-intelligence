"""`GET /health`: API and database readiness, without exposing credentials or error text."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from priorauth import __version__
from priorauth.api.deps import engine_dep, settings_dep
from priorauth.config import Settings
from priorauth.db.session import check_database
from priorauth.errors import ErrorCode
from priorauth.llm.check import llm_configured
from priorauth.logging import get_logger

router = APIRouter(tags=["health"])
log = get_logger(__name__)


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    api: Literal["ok"]
    database: Literal["ok", "unavailable"]
    version: str
    execution_mode: Literal["demo", "llm"]
    # True only in llm mode when the extractor can start (credentials resolve, or replay-only
    # cache). Never the key itself.
    llm_configured: bool = False
    # The configured model id in llm mode (null in demo mode). Never a secret.
    llm_model: str | None = None


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={503: {"model": HealthResponse, "description": "Database unavailable"}},
)
def health(
    response: Response,
    engine: Annotated[Engine, Depends(engine_dep)],
    settings: Annotated[Settings, Depends(settings_dep)],
) -> HealthResponse:
    database: Literal["ok", "unavailable"] = "ok"
    try:
        check_database(engine)
    except SQLAlchemyError as exc:
        # Log the exception type only: driver messages can include host and user names.
        log.warning(
            "health.database_unavailable",
            code=ErrorCode.DATABASE_UNAVAILABLE.value,
            error_type=type(exc).__name__,
        )
        database = "unavailable"
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return HealthResponse(
        status="ok" if database == "ok" else "degraded",
        api="ok",
        database=database,
        version=__version__,
        execution_mode=settings.execution_mode,
        llm_configured=settings.execution_mode == "llm" and llm_configured(settings),
        llm_model=settings.llm_model if settings.execution_mode == "llm" else None,
    )
