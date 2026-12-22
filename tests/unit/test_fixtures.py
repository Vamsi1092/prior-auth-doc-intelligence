"""The committed synthetic packets (M2): labels, spans, regeneration and expected statuses."""

import hashlib
import json
from pathlib import Path

import pytest

from priorauth.documents.extract import extract_document
from priorauth.domain.canonical import canonicalize
from priorauth.domain.enums import QuoteMatch, Status, ValidationStatus
from priorauth.domain.facts import FactLLM
from priorauth.domain.policy import Leaf
from priorauth.domain.rules import Coverage, evaluate
from priorauth.evidence.validate import SegmentText, validate_fact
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


def test_there_are_thirty_cases_ten_dev_and_twenty_heldout() -> None:
    assert [p.name for p in CASE_DIRS] == [f"case_{i:03d}" for i in range(1, 31)]
    splits = [load_spec(d).case.split for d in CASE_DIRS]
    assert splits.count("dev") == 10
    assert splits.count("heldout") == 20


def test_groups_never_straddle_splits() -> None:
    """Variants that share a base note family stay in one split (plan §8.1)."""
    split_of: dict[str, set[str]] = {}
    for d in CASE_DIRS:
        meta = load_spec(d).case
        split_of.setdefault(meta.effective_group, set()).add(meta.split)
    assert {g: s for g, s in split_of.items() if len(s) > 1} == {}


@pytest.mark.parametrize("split", ["dev", "heldout"])
def test_every_status_appears_in_both_splits(split: str) -> None:
    """The coverage matrix (plan §8.1): each split exercises every status."""
    seen = {
        f.status
        for d in CASE_DIRS
        if (spec := load_spec(d)).case.split == split
        for f in spec.expected.findings.values()
    }
    assert seen == set(Status)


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


@pytest.mark.parametrize("case_dir", CASE_DIRS, ids=lambda p: p.name)
def test_document_outcomes_and_warnings_match_the_extractor(case_dir: Path) -> None:
    """Intake (M3) reproduces each file's expected outcome, error code and injection warning."""
    spec = load_spec(case_dir)
    warned: set[str] = set()
    for name, doc in spec.expected.documents.items():
        path = case_dir / "docs" / name
        media_type = "application/pdf" if path.suffix == ".pdf" else "text/plain"
        result = extract_document(path.read_bytes(), media_type)
        assert result.status.value == doc.outcome, name
        assert (result.error_code.value if result.error_code else None) == doc.error_code, name
        if any(w["kind"] == "instruction_like_text" for w in result.warnings):
            warned.add(name)
    assert warned == {w.file for w in spec.expected.warnings}


@pytest.mark.parametrize("case_dir", CASE_DIRS, ids=lambda p: p.name)
def test_every_labelled_fact_validates_exactly_in_its_segment(case_dir: Path) -> None:
    """Each label, cited against the segment that holds it, passes the validator EXACT with no
    guard note: every duration, date and side it claims is literally in the quote."""
    labels = _labels(case_dir)
    facts = labels["facts"]
    assert isinstance(facts, list)
    for item in facts:
        path = case_dir / "docs" / item["file"]
        media_type = "application/pdf" if path.suffix == ".pdf" else "text/plain"
        segments = extract_document(path.read_bytes(), media_type).segments
        start, end = item["span"]
        holder = [s for s in segments if s.doc_char_start <= start and end <= s.doc_char_end]
        assert len(holder) == 1, f"{item['marker']} is not inside one segment"
        fact = FactLLM.model_validate({**item["label"], "segment_id": "s", "quote": item["quote"]})
        result = validate_fact(
            fact, SegmentText(segment_id="s", document_id="d", text=holder[0].canonical_text)
        )
        assert result.status is ValidationStatus.VALID, item["marker"]
        assert result.quote_match is QuoteMatch.EXACT, item["marker"]
        assert result.ambiguity == (), (item["marker"], result.ambiguity)


def test_patient_refs_are_synthetic_and_unique() -> None:
    refs = [load_spec(d).case.patient_ref for d in CASE_DIRS]
    assert all(r.startswith("SYN-") for r in refs)
    assert len(set(refs)) == len(refs)


def test_scenarios_cover_every_status() -> None:
    seen = {f.status for d in CASE_DIRS for f in load_spec(d).expected.findings.values()}
    assert seen == set(Status)
