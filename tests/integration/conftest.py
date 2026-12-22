"""Integration fixtures: a migrated test database, cleaned between tests, and an API client.

Needs `docker compose up -d db`. The test database is TEST_DATABASE_URL (default `priorauth_test`).
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from priorauth.api.deps import engine_dep, settings_dep
from priorauth.api.main import create_app
from priorauth.config import Settings, get_settings
from priorauth.db.session import make_engine
from priorauth.domain.policy import Policy
from priorauth.services import policies
from tests.builders import DEMO_POLICY_PATH

ROOT = Path(__file__).parents[2]
APP_TABLES = [
    "report_snapshots",
    "review_actions",
    "run_events",
    "workflow_jobs",
    "finding_evidence",
    "findings",
    "extracted_facts",
    "run_documents",
    "analysis_runs",
    "document_segments",
    "documents",
    "cases",
    "policy_requirements",
    "policy_versions",
]


def alembic_config(url: str) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    return config


@pytest.fixture(scope="session")
def test_url() -> str:
    return get_settings().test_database_url.get_secret_value()


@pytest.fixture(scope="session")
def engine(test_url: str) -> Iterator[Engine]:
    command.upgrade(alembic_config(test_url), "head")
    eng = make_engine(test_url)
    yield eng
    eng.dispose()


@pytest.fixture(autouse=True)
def clean_db(request: pytest.FixtureRequest) -> Iterator[None]:
    if "engine" not in request.fixturenames:
        yield
        return
    eng: Engine = request.getfixturevalue("engine")
    tables = [t for t in _existing_tables(eng) if t in APP_TABLES or t in EXTRA_TABLES]
    if tables:
        with eng.begin() as conn:
            # TRUNCATE does not fire row-level triggers, so immutable tables can be cleared.
            conn.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    yield


EXTRA_TABLES: list[str] = []  # later milestones append their tables


def _existing_tables(eng: Engine) -> list[str]:
    with eng.connect() as conn:
        rows = conn.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ).scalars()
        return list(rows)


@pytest.fixture
def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture
def app_settings(tmp_path: Path) -> Settings:
    return get_settings().model_copy(update={"storage_dir": tmp_path / "storage"})


@pytest.fixture
def client(engine: Engine, app_settings: Settings) -> Iterator[TestClient]:
    app = create_app(app_settings)
    app.dependency_overrides[engine_dep] = lambda: engine
    app.dependency_overrides[settings_dep] = lambda: app_settings
    with TestClient(app) as test_client:
        yield test_client


def demo_policy_model() -> Policy:
    from tests.builders import demo_policy

    return demo_policy()


@pytest.fixture
def confirmed_policy_id(session_factory: sessionmaker[Session]) -> str:
    with session_factory() as session:
        version = policies.import_policy(
            session,
            demo_policy_model(),
            source_bytes=DEMO_POLICY_PATH.read_bytes(),
            confirm_as="test:maintainer",
        )
        return str(version.id)
