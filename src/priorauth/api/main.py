"""FastAPI app factory and exception handlers.

Run locally: `uv run uvicorn priorauth.api.main:app --reload --host 127.0.0.1 --port 8000`
"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from priorauth import __version__
from priorauth.api.routes import cases, documents, health, policies, reviews, runs, stats
from priorauth.config import Settings, get_settings
from priorauth.errors import AppError, ErrorCode
from priorauth.logging import configure_logging, get_logger

log = get_logger(__name__)


async def _app_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)  # noqa: S101 - registered for AppError only
    log.info("api.app_error", code=exc.code.value, status_code=exc.status_code)
    return JSONResponse(status_code=exc.status_code, content={"error": exc.to_dict()})


async def _unhandled_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    log.error("api.unhandled_error", error_type=type(exc).__name__)
    body = {"error": {"code": ErrorCode.INTERNAL.value, "message": "Internal server error"}}
    return JSONResponse(status_code=500, content=body)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(
        settings.log_level,
        json_output=settings.app_env != "local",
        log_document_text=settings.log_document_text,
    )

    app = FastAPI(
        title="Prior Authorization Documentation Intelligence",
        version=__version__,
        description="Evidence-cited documentation checks with human review. Synthetic data only.",
    )
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(Exception, _unhandled_error_handler)
    app.include_router(health.router)
    app.include_router(policies.router)
    app.include_router(cases.router)
    app.include_router(documents.router)
    app.include_router(runs.router)
    app.include_router(reviews.router)
    app.include_router(stats.router)
    return app


app = create_app()
