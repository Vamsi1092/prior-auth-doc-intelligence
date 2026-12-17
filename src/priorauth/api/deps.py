"""FastAPI dependencies. Tests swap these through `app.dependency_overrides`."""

from sqlalchemy import Engine

from priorauth.config import Settings, get_settings
from priorauth.db.session import get_engine


def settings_dep() -> Settings:
    return get_settings()


def engine_dep() -> Engine:
    return get_engine()
