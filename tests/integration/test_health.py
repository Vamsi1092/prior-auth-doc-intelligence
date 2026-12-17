import pytest

from priorauth.config import Settings
from priorauth.db.session import make_engine
from tests.conftest import ClientFactory

pytestmark = pytest.mark.integration


def test_health_reports_ok_when_database_is_up(
    client_for: ClientFactory, settings: Settings
) -> None:
    client = client_for(make_engine(settings.test_database_url.get_secret_value()))

    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["api"] == "ok"
    assert body["database"] == "ok"
    assert body["execution_mode"] in {"demo", "llm"}
