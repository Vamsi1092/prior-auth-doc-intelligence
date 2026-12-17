"""Print the PRD example checklist, evaluated by the real rule engine from hand-built facts.

    uv run python scripts/rules_demo.py

All data here is synthetic. The facts stand in for what the extractor will produce in M4/M5.
"""

from datetime import date
from pathlib import Path

import yaml

from priorauth.domain.enums import (
    FactType,
    ImagingModality,
    Laterality,
    Pathway,
    Status,
    TemporalState,
    TreatmentKind,
)
from priorauth.domain.facts import Fact
from priorauth.domain.policy import Leaf, Policy
from priorauth.domain.rules import CaseContext, Coverage, Finding, evaluate

POLICY_PATH = Path(__file__).parents[1] / "fixtures" / "policies" / "demo_knee_mri_v1.yaml"

# Icon plus word, never colour alone (accessibility NFR).
MARK = {
    Status.SUPPORTED: "[+] Supported",
    Status.INSUFFICIENT: "[~] Insufficient",
    Status.NOT_FOUND: "[ ] Not found",
    Status.CONFLICTING: "[x] Conflicting",
    Status.NEEDS_REVIEW: "[?] Needs review",
    Status.NOT_APPLICABLE: "[-] Not applicable",
}

CASE = CaseContext(
    pathway=Pathway.NON_INJURY_PERSISTENT_PAIN,
    laterality=Laterality.LEFT,
    request_date=date(2026, 11, 1),
)

FACTS = [
    Fact(
        fact_id="F1",
        document_id="D1",
        segment_id="S-1a2b",
        fact_type=FactType.SYMPTOM,
        description="ongoing left knee discomfort",
        body_site="knee",
        laterality=Laterality.LEFT,
        temporal_state=TemporalState.ONGOING,
        quote="Patient reports ongoing left knee discomfort.",
    ),
    Fact(
        fact_id="F2",
        document_id="D2",
        segment_id="S-7f3a",
        fact_type=FactType.CONSERVATIVE_TREATMENT,
        description="home exercises undertaken",
        treatment_kind=TreatmentKind.HOME_EXERCISE,
        temporal_state=TemporalState.COMPLETED,
        quote="Home exercises were undertaken.",
    ),
    Fact(
        fact_id="F3",
        document_id="D2",
        segment_id="S-91bc",
        fact_type=FactType.PHYSICAL_EXAM_FINDING,
        description="tenderness of the right knee",
        body_site="knee",
        laterality=Laterality.RIGHT,
        temporal_state=TemporalState.ONGOING,
        quote="Exam: tenderness over the right knee joint line.",
    ),
    Fact(
        fact_id="F4",
        document_id="D3",
        segment_id="S-c4d5",
        fact_type=FactType.IMAGING_STUDY,
        description="left knee X-ray",
        body_site="knee",
        imaging_modality=ImagingModality.XRAY,
        laterality=Laterality.LEFT,
        temporal_state=TemporalState.COMPLETED,
        date_text="2026-10-02",
        event_date=date(2026, 10, 2),
        quote="X-ray left knee, 2026-10-02: mild joint space narrowing.",
    ),
]


def _depths(policy: Policy) -> dict[str, int]:
    depths = {policy.root: 0}
    for node in policy.walk():
        for child in policy.children(node.id):
            depths[child] = depths[node.id] + 1
    return depths


def _print(policy: Policy, findings: tuple[Finding, ...]) -> None:
    depths = _depths(policy)
    for finding in findings:
        node = policy.node(finding.requirement_id)
        indent = "  " * depths[node.id]
        print(f"{indent}{MARK[finding.status]:<20} {node.id}  {node.title}")
        if isinstance(node, Leaf):
            print(f"{indent}{'':<20}   {finding.explanation}")
            if finding.clarification_question:
                print(f"{indent}{'':<20}   Question: {finding.clarification_question}")


def main() -> None:
    policy = Policy.model_validate(yaml.safe_load(POLICY_PATH.read_text(encoding="utf-8")))
    findings = evaluate(policy, FACTS, CASE, Coverage())

    print(f"{policy.meta.payer}: {policy.meta.policy_id} v{policy.meta.version}")
    print(f"{policy.meta.title}. SYNTHETIC DEMO, not a real policy or patient.")
    print(f"Case: {CASE.pathway}, {CASE.laterality} knee, requested {CASE.request_date}\n")
    _print(policy, findings)

    counts: dict[Status, int] = {}
    for f in findings:
        if isinstance(policy.node(f.requirement_id), Leaf):
            counts[f.status] = counts.get(f.status, 0) + 1
    summary = ", ".join(f"{MARK[s]}: {n}" for s, n in counts.items())
    print(f"\nRequirement counts: {summary}")
    print("Reviewed by a human before any use. 'Supported' never means 'authorized'.")


if __name__ == "__main__":
    main()
