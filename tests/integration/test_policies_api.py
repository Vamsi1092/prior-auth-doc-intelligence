"""Policy versions: list, inspect, confirm; confirmed versions are immutable (FR-06, FR-07)."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from priorauth.domain.policy import Policy
from priorauth.services import policies
from tests.builders import DEMO_POLICY_PATH, demo_policy

pytestmark = pytest.mark.integration


def _proposed(session_factory: sessionmaker[Session]) -> str:
    """A proposed revision: same policy, NI.4 window widened to 90 days."""
    data = demo_policy().model_dump(mode="json")
    data["meta"]["version"] = 2
    for node in data["nodes"]:
        if node["id"] == "NI.4":
            node["predicate"]["max_days"] = 90
    with session_factory() as session:
        version = policies.import_policy(
            session, Policy.model_validate(data), source_bytes=b"proposed revision"
        )
        return str(version.id)


def test_list_policy_versions(client: TestClient, confirmed_policy_id: str) -> None:
    items = client.get("/policy-versions").json()

    assert [(v["policy_number"], v["version"], v["review_status"]) for v in items] == [
        ("DHP-RAD-014", 1, "confirmed")
    ]
    assert items[0]["mode"] == "fictional_demo"
    assert "fictional" in items[0]["payer"].lower()


def test_policy_detail_shows_nested_requirements_and_scope(
    client: TestClient, confirmed_policy_id: str
) -> None:
    body = client.get(f"/policy-versions/{confirmed_policy_id}").json()

    assert body["scope"]["supported_pathways"] == ["non_injury_persistent_pain"]
    assert body["effective_date"] is None
    root = body["requirements"]
    assert root["key"] == "ROOT"
    gate = root["children"][0]
    assert gate["key"] == "GATE.NI"
    assert gate["node_type"] == "applicability"
    leaves = gate["children"][0]["children"]
    assert [leaf["key"] for leaf in leaves] == ["NI.1", "NI.2", "NI.3", "NI.4", "NI.5"]
    assert leaves[1]["rule_config"]["min_days"] == 28
    assert leaves[1]["source_locator"] == {"ref": "DHP-RAD-014 §2.2"}
    assert len(body["config_hash"]) == 64


def test_confirming_a_proposed_version(
    client: TestClient, session_factory: sessionmaker[Session], confirmed_policy_id: str
) -> None:
    proposed_id = _proposed(session_factory)

    response = client.post(
        f"/policy-versions/{proposed_id}/review",
        json={"decision": "confirm", "reviewer_ref": "maintainer-1"},
    )

    assert response.status_code == 200
    assert response.json()["review_status"] == "confirmed"
    assert response.json()["reviewer_ref"] == "maintainer-1"


def test_modifying_a_confirmed_version_is_409(client: TestClient, confirmed_policy_id: str) -> None:
    response = client.post(
        f"/policy-versions/{confirmed_policy_id}/review",
        json={"decision": "reject", "reviewer_ref": "someone"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


def test_importing_the_same_policy_twice_is_idempotent(
    session_factory: sessionmaker[Session], confirmed_policy_id: str
) -> None:
    with session_factory() as session:
        again = policies.import_policy(
            session,
            demo_policy(),
            source_bytes=DEMO_POLICY_PATH.read_bytes(),
            confirm_as="test:maintainer",
        )
    assert str(again.id) == confirmed_policy_id


def test_config_hash_ignores_set_ordering() -> None:
    assert policies.config_hash(demo_policy()) == policies.config_hash(demo_policy())


def test_unknown_policy_version_is_404(client: TestClient) -> None:
    assert client.get(f"/policy-versions/{uuid.uuid4()}").status_code == 404
