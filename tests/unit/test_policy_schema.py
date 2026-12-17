import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from priorauth.domain.policy import Leaf, Policy

FIXTURE = Path(__file__).parents[2] / "fixtures" / "policies" / "demo_knee_mri_v1.yaml"


def _valid() -> dict[str, Any]:
    return {
        "meta": {
            "policy_id": "TEST-1",
            "version": 1,
            "title": "Test policy",
            "payer": "Test Plan (fictional)",
            "supported_pathways": ["non_injury_persistent_pain"],
        },
        "root": "ROOT",
        "nodes": [
            {"id": "ROOT", "kind": "all", "title": "Root", "children": ["GATE"]},
            {
                "id": "GATE",
                "kind": "applicability",
                "title": "Non-injury pathway",
                "condition": {"case_field": "pathway", "equals": "non_injury_persistent_pain"},
                "child": "A",
            },
            {"id": "A", "kind": "any", "title": "Either", "children": ["A.1", "A.2"]},
            {
                "id": "A.1",
                "kind": "leaf",
                "title": "Symptom",
                "predicate": {"name": "fact_present", "fact_type": "symptom", "body_site": "knee"},
            },
            {
                "id": "A.2",
                "kind": "leaf",
                "title": "Treatment",
                "predicate": {
                    "name": "explicit_duration_at_least",
                    "fact_type": "conservative_treatment",
                    "min_days": 28,
                    "temporal_states": ["completed", "ongoing"],
                },
            },
        ],
    }


def _node(data: dict[str, Any], node_id: str) -> dict[str, Any]:
    node: dict[str, Any] = next(n for n in data["nodes"] if n["id"] == node_id)
    return node


def _invalid(data: dict[str, Any], match: str) -> None:
    with pytest.raises(ValidationError, match=match):
        Policy.model_validate(data)


def test_valid_policy_parses_into_typed_nodes() -> None:
    policy = Policy.model_validate(_valid())

    leaf = policy.node("A.1")
    assert isinstance(leaf, Leaf)
    assert leaf.predicate.name == "fact_present"
    assert policy.children("A") == ("A.1", "A.2")
    assert policy.children("GATE") == ("A",)


def test_cycle_is_rejected() -> None:
    data = _valid()
    _node(data, "A")["children"].append("ROOT")
    _invalid(data, "cycle")


def test_self_reference_is_rejected() -> None:
    data = _valid()
    _node(data, "A")["children"].append("A")
    _invalid(data, "cycle")


def test_dangling_reference_is_rejected() -> None:
    data = _valid()
    _node(data, "A")["children"].append("NOPE")
    _invalid(data, "unknown node 'NOPE'")


def test_missing_root_is_rejected() -> None:
    data = _valid()
    data["root"] = "MISSING"
    _invalid(data, "root 'MISSING'")


def test_duplicate_ids_are_rejected() -> None:
    data = _valid()
    data["nodes"].append(copy.deepcopy(_node(data, "A.1")))
    _invalid(data, "duplicate node id 'A.1'")


def test_empty_group_is_rejected() -> None:
    data = _valid()
    _node(data, "A")["children"] = []
    _invalid(data, "at least 1 item")


def test_shared_child_is_rejected() -> None:
    data = _valid()
    _node(data, "ROOT")["children"].append("A.1")
    _invalid(data, "more than one parent")


def test_unreachable_node_is_rejected() -> None:
    data = _valid()
    data["nodes"].append(
        {
            "id": "ORPHAN",
            "kind": "leaf",
            "title": "Orphan",
            "predicate": {"name": "fact_present", "fact_type": "symptom"},
        }
    )
    _invalid(data, "unreachable")


def test_unknown_predicate_is_rejected() -> None:
    data = _valid()
    _node(data, "A.1")["predicate"] = {"name": "run_python", "code": "1+1"}
    _invalid(data, "run_python")


def test_unknown_node_kind_is_rejected() -> None:
    data = _valid()
    _node(data, "A")["kind"] = "xor"
    _invalid(data, "xor")


def test_wrong_parameter_type_is_rejected() -> None:
    data = _valid()
    _node(data, "A.2")["predicate"]["min_days"] = "28"
    _invalid(data, "min_days")


def test_unknown_parameter_is_rejected() -> None:
    data = _valid()
    _node(data, "A.1")["predicate"]["expression"] = "len(facts) > 0"
    _invalid(data, "expression")


def test_unknown_enum_value_is_rejected() -> None:
    data = _valid()
    _node(data, "A.1")["predicate"]["fact_type"] = "vibes"
    _invalid(data, "fact_type")


def test_unknown_pathway_in_condition_is_rejected() -> None:
    data = _valid()
    _node(data, "GATE")["condition"]["equals"] = "teleportation"
    _invalid(data, "teleportation")


def test_errors_are_reported_together() -> None:
    data = _valid()
    _node(data, "A")["children"].append("NOPE")
    data["nodes"].append(copy.deepcopy(_node(data, "A.1")))
    with pytest.raises(ValidationError) as info:
        Policy.model_validate(data)
    message = str(info.value)
    assert "NOPE" in message
    assert "duplicate" in message


def test_demo_policy_fixture_is_valid() -> None:
    policy = Policy.model_validate(yaml.safe_load(FIXTURE.read_text(encoding="utf-8")))

    assert policy.meta.policy_id == "DHP-RAD-014"
    assert "fictional" in policy.meta.payer.lower()
    leaves = [n.id for n in policy.nodes if isinstance(n, Leaf)]
    assert leaves == ["NI.1", "NI.2", "NI.3", "NI.4", "NI.5", "AI.1"]
