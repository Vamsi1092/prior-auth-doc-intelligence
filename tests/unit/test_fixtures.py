"""The committed synthetic packets (M2): labels, spans, regeneration and expected statuses."""

import hashlib
import json
from pathlib import Path

import pytest

from priorauth.domain.canonical import canonicalize
from priorauth.domain.enums import Status
from priorauth.domain.policy import Leaf
from priorauth.domain.rules import Coverage, evaluate
from priorauth.synthetic.generate import (
    CASES_DIR,
    case_context,
    extract_text,
    generate_case,
    label_facts,
    load_spec,
)
from tests.builders import demo_policy

CASE_DIRS = sorted(p for p in CASES_DIR.iterdir() if (p / "spec.yaml").exists())
POLICY = demo_policy()
LEAVES = [n.id for n in POLICY.nodes if isinstance(n, Leaf)]


def _labels(case_dir: Path) -> dict[str, object]:
    data: dict[str, object] = json.loads((case_dir / "labels.json").read_text(encoding="utf-8"))
    return data


def test_there_are_five_cases() -> None:
    assert [p.name for p in CASE_DIRS] == [f"case_00{i}" for i in range(1, 6)]


@pytest.mark.parametrize("case_dir", CASE_DIRS, ids=lambda p: p.name)
def test_every_leaf_has_an_expected_status_with_a_reason(case_dir: Path) -> None:
    spec = load_spec(case_dir)
    assert sorted(spec.expected.findings) == sorted(LEAVES)
    assert all(len(f.why) >= 10 for f in spec.expected.findings.values())


@pytest.mark.parametrize("case_dir", CASE_DIRS, ids=lambda p: p.name)
def test_every_labelled_span_is_located_in_the_extracted_text(case_dir: Path) -> None:
    spec = load_spec(case_dir)
    labels = _labels(case_dir)
    facts = labels["facts"]
    assert isinstance(facts, list)
    assert len(facts) == len(spec.facts)
    for fact in facts:
        text = canonicalize(extract_text(case_dir / "docs" / fact["file"]))
        start, end = fact["span"]
        assert text[start:end] == fact["quote"], fact["marker"]


@pytest.mark.parametrize("case_dir", CASE_DIRS, ids=lambda p: p.name)
def test_committed_files_match_their_recorded_hashes(case_dir: Path) -> None:
    documents = _labels(case_dir)["documents"]
    assert isinstance(documents, list)
    for doc in documents:
        data = (case_dir / "docs" / doc["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == doc["sha256"], doc["file"]


@pytest.mark.parametrize("case_dir", CASE_DIRS, ids=lambda p: p.name)
def test_regeneration_is_identical(case_dir: Path, tmp_path: Path) -> None:
    generate_case(load_spec(case_dir), tmp_path)

    assert json.loads((tmp_path / "labels.json").read_text(encoding="utf-8")) == _labels(case_dir)
    for committed in sorted((case_dir / "docs").iterdir()):
        regenerated = tmp_path / "docs" / committed.name
        assert regenerated.read_bytes() == committed.read_bytes(), committed.name


@pytest.mark.parametrize("case_dir", CASE_DIRS, ids=lambda p: p.name)
def test_rule_engine_reproduces_expected_statuses_from_labelled_facts(case_dir: Path) -> None:
    spec = load_spec(case_dir)
    unreadable = tuple(
        name for name, doc in sorted(spec.expected.documents.items()) if doc.outcome == "failed"
    )
    findings = evaluate(
        POLICY,
        label_facts(spec, _labels(case_dir)),
        case_context(spec),
        Coverage(unreadable_documents=unreadable),
    )
    actual = {f.requirement_id: f.status for f in findings if f.requirement_id in LEAVES}
    expected = {k: v.status for k, v in spec.expected.findings.items()}
    assert actual == expected


@pytest.mark.parametrize("case_dir", CASE_DIRS, ids=lambda p: p.name)
def test_failed_documents_yield_no_text(case_dir: Path) -> None:
    spec = load_spec(case_dir)
    for name, doc in spec.expected.documents.items():
        text = extract_text(case_dir / "docs" / name)
        assert bool(text.strip()) == (doc.outcome == "processed"), name


def test_patient_refs_are_synthetic_and_unique() -> None:
    refs = [load_spec(d).case.patient_ref for d in CASE_DIRS]
    assert all(r.startswith("SYN-") for r in refs)
    assert len(set(refs)) == len(refs)


def test_scenarios_cover_every_status() -> None:
    seen = {f.status for d in CASE_DIRS for f in load_spec(d).expected.findings.values()}
    assert seen == set(Status)
