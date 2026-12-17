"""Small builders for hand-built (synthetic) facts and cases in tests."""

import itertools
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from priorauth.domain.enums import FactType, Laterality, Pathway
from priorauth.domain.facts import Fact
from priorauth.domain.policy import Policy
from priorauth.domain.rules import CaseContext

DEMO_POLICY_PATH = Path(__file__).parents[1] / "fixtures" / "policies" / "demo_knee_mri_v1.yaml"
REQUEST_DATE = date(2026, 11, 1)

_ids = itertools.count(1)


def demo_policy() -> Policy:
    return Policy.model_validate(yaml.safe_load(DEMO_POLICY_PATH.read_text(encoding="utf-8")))


def case(
    pathway: Pathway | None = Pathway.NON_INJURY_PERSISTENT_PAIN,
    laterality: Laterality = Laterality.LEFT,
) -> CaseContext:
    return CaseContext(pathway=pathway, laterality=laterality, request_date=REQUEST_DATE)


def fact(fact_type: FactType, **fields: Any) -> Fact:
    """A valid fact with sensible defaults; pass `fact_id=` to pin the ID."""
    fact_id = fields.pop("fact_id", f"F{next(_ids)}")
    data: dict[str, Any] = {
        "fact_id": fact_id,
        "document_id": "D1",
        "segment_id": "S-1",
        "description": fact_type.value,
        "quote": fields.get("description", fact_type.value),
        "body_site": "knee",
        "fact_type": fact_type,
    }
    data.update(fields)
    return Fact.model_validate(data)
