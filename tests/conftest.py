from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from priorauth.api.deps import engine_dep
from priorauth.api.main import create_app
from priorauth.config import Settings, get_settings

ClientFactory = Callable[[Engine], TestClient]


@pytest.fixture
def settings() -> Settings:
    return get_settings()


@pytest.fixture
def client_for(settings: Settings) -> Iterator[ClientFactory]:
    """Build a TestClient whose database dependency points at the given engine."""
    engines: list[Engine] = []

    def factory(engine: Engine) -> TestClient:
        engines.append(engine)
        app = create_app(settings)
        app.dependency_overrides[engine_dep] = lambda: engine
        return TestClient(app)

    yield factory
    for engine in engines:
        engine.dispose()
