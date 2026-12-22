"""FastAPI dependencies. Tests swap `engine_dep` and `settings_dep` via dependency_overrides."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from priorauth.config import Settings, get_settings
from priorauth.db.session import get_engine
from priorauth.storage import LocalStorage


def settings_dep() -> Settings:
    return get_settings()


def engine_dep() -> Engine:
    return get_engine()


def session_dep(engine: Annotated[Engine, Depends(engine_dep)]) -> Iterator[Session]:
    with Session(bind=engine, expire_on_commit=False) as session:
        yield session


def storage_dep(settings: Annotated[Settings, Depends(settings_dep)]) -> LocalStorage:
    return LocalStorage(settings.storage_dir)


SettingsDep = Annotated[Settings, Depends(settings_dep)]
SessionDep = Annotated[Session, Depends(session_dep)]
StorageDep = Annotated[LocalStorage, Depends(storage_dep)]
