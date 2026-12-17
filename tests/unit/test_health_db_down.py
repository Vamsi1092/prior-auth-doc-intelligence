"""`/health` with an unreachable database. Needs no running database, so it is a unit test."""

from priorauth.db.session import make_engine
from tests.conftest import ClientFactory

# Port 1 on loopback: nothing listens there, so the connection is refused.
_UNREACHABLE = "postgresql+psycopg://someuser:hunter2-not-real@127.0.0.1:1/nodb"


def test_health_reports_degraded_when_database_is_down(client_for: ClientFactory) -> None:
    client = client_for(make_engine(_UNREACHABLE, connect_timeout_s=1))

    response = client.get("/health")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["api"] == "ok"
    assert body["database"] == "unavailable"


def test_health_never_exposes_connection_details(client_for: ClientFactory) -> None:
    client = client_for(make_engine(_UNREACHABLE, connect_timeout_s=1))

    text = client.get("/health").text

    for leaked in ("someuser", "hunter2", "127.0.0.1", "nodb", "postgresql"):
        assert leaked not in text
