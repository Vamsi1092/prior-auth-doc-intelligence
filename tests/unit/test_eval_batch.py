"""Batch evaluation and its report (plan §8.6, §8.7, M8): offline, dev split only.

Nothing here runs an approach on the held-out split; held-out runs are only checked for being
refused when the labels drift from the lock.
"""

import io
import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from priorauth.config import Settings
from priorauth.eval.batch import BatchOptions, main, run_approach
from priorauth.eval.heldout import read_lock
from priorauth.eval.metrics import summarize_results
from priorauth.eval.pipeline import CASES_DIR, CaseResult, CitationStats, list_cases, load_case
from priorauth.eval.pipeline import load_policy as load_eval_policy
from priorauth.eval.report import (
    ApproachRun,
    categorize,
    fmt_ratio,
    match_label,
    per_requirement_confusion,
    render_report,
    requirement_info,
)
from priorauth.eval.run_eval import LLMOptions
from priorauth.llm.cache import CacheMode

POLICY = load_eval_policy()
INFO = requirement_info(POLICY)


def _settings() -> Settings:
    return Settings(_env_file=None, anthropic_api_key=None)


def _result(**overrides: object) -> CaseResult:
    base = CaseResult(
        case_key="case_x",
        split="dev",
        scenario="s",
        expected={"NI.1": "supported", "NI.2": "insufficient"},
        predicted={"NI.1": "supported", "NI.2": "supported"},
        citations=CitationStats(),
        facts_returned=0,
        facts_valid=0,
        unreadable=(),
        instruction_like=(),
    )
    return replace(base, **overrides)  # type: ignore[arg-type]


# ------------------------------------------------------------------ report helpers


def test_ratios_always_show_their_denominator() -> None:
    assert fmt_ratio(3, 4) == "0.75 (3/4)"
    assert fmt_ratio(0, 0) == "n/a (0/0)"


def test_per_requirement_confusion_counts_by_hand() -> None:
    results = [
        _result(),
        _result(case_key="case_y", predicted={"NI.1": "not_found", "NI.2": "supported"}),
    ]
    table = per_requirement_confusion(results)
    assert table["NI.1"] == {"correct": 1, "total": 2, "supported->not_found": 1}
    assert table["NI.2"] == {"correct": 0, "total": 2, "insufficient->supported": 2}


def test_requirement_info_comes_from_the_policy() -> None:
    assert INFO["NI.2"].fact_types == {"conservative_treatment"}
    assert INFO["NI.5"].fact_types == {"symptom", "physical_exam_finding", "imaging_study"}
    assert "laterality" in INFO["NI.5"].attributes
    assert "laterality" not in INFO["NI.2"].attributes


LABEL: dict[str, Any] = {
    "marker": "E3",
    "file": "02_pt.pdf",
    "quote": "Pt completed 6 weeks of PT",
    "label": {
        "fact_type": "conservative_treatment",
        "negated": False,
        "temporal_state": "completed",
        "duration": {"value": 6, "unit": "week"},
        "date_text": None,
    },
}


def test_facts_match_labels_by_document_type_and_overlap() -> None:
    fact = {
        "document_id": "02_pt.pdf",
        "fact_type": "conservative_treatment",
        "quote": "Summary: Pt completed 6 weeks of PT focusing on quads.",
    }
    assert match_label(fact, [LABEL]) == LABEL
    assert match_label({**fact, "document_id": "other.txt"}, [LABEL]) == {}
    assert match_label({**fact, "fact_type": "symptom"}, [LABEL]) == {}
    assert match_label({**fact, "quote": "unrelated words entirely"}, [LABEL]) == {}


def _with_fact(fact: Mapping[str, Any], outcome: str, reason: str) -> CaseResult:
    return _result(
        facts=({"fact_id": "F1", "document_id": "02_pt.pdf", **fact},),
        findings=(
            {
                "requirement_id": "NI.2",
                "status": "supported",
                "calculation": {
                    "rule": "explicit_duration_at_least",
                    "facts": [{"fact_id": "F1", "outcome": outcome, "reason": reason}],
                },
            },
        ),
    )


def test_a_misread_attribute_is_categorised() -> None:
    fact = {**LABEL["label"], "quote": LABEL["quote"], "temporal_state": "planned"}
    result = _with_fact(fact, "unmet", "temporal_state_not_allowed")
    result = replace(result, expected={"NI.2": "supported"}, predicted={"NI.2": "insufficient"})
    category, detail = categorize(result, "NI.2", [LABEL], INFO["NI.2"], "keyword")
    assert category == "temporal error"
    assert "E3" in detail


def test_an_unlabelled_deciding_fact_is_spurious() -> None:
    fact = {"fact_type": "conservative_treatment", "quote": "Gym 2x/week for 8 weeks"}
    result = _with_fact(fact, "support", "meets_all_constraints")
    category, _ = categorize(result, "NI.2", [LABEL], INFO["NI.2"], "keyword")
    assert category == "spurious fact"


def test_a_missing_label_is_an_extraction_miss_or_validator_rejection() -> None:
    result = _result(
        expected={"NI.2": "supported"},
        predicted={"NI.2": "not_found"},
        findings=({"requirement_id": "NI.2", "status": "not_found", "calculation": {"facts": []}},),
    )
    assert categorize(result, "NI.2", [LABEL], INFO["NI.2"], "llm")[0] == "extraction miss"
    rejected = replace(result, citations=CitationStats(not_found=2))
    assert categorize(rejected, "NI.2", [LABEL], INFO["NI.2"], "llm")[0] == "validator rejection"


def test_failures_and_single_prompt_errors_are_categorised() -> None:
    failed = _result(error_code="PROVIDER_REFUSED")
    assert categorize(failed, "NI.2", [], INFO["NI.2"], "llm")[0] == "extraction failure"
    judged = _result(findings=({"requirement_id": "NI.2", "rationale": "PT done"},))
    assert categorize(judged, "NI.2", [], INFO["NI.2"], "single_prompt") == (
        "judged directly",
        "PT done",
    )


def test_report_includes_failures_and_skipped_approaches() -> None:
    ok = _result()
    failed = _result(case_key="case_z", error_code="EXTRACTION_INVALID", error_message="bad")
    runs = [
        ApproachRun("keyword", (ok, failed), summarize_results([ok, failed])),
        ApproachRun("llm", skipped="no recorded responses"),
    ]
    text, errors = render_report(
        split="dev",
        date="2026-12-22",
        runs=runs,
        labels_by_case={},
        policy=POLICY,
        config={"modes": {"keyword": "rules", "llm": "replay"}},
    )
    assert "| keyword | 2 | 1 | 0.50 (2/4)" in text
    assert "skipped: no recorded responses" in text
    assert "case_z: EXTRACTION_INVALID - bad" in text
    assert {e.category for e in errors if e.case_key == "case_z"} == {"extraction failure"}


# ------------------------------------------------------------------ batch runner (dev only)


def test_offline_batch_on_dev_writes_every_file(tmp_path: Path) -> None:
    out = tmp_path / "out"
    stream = io.StringIO()
    argv = [
        "--split", "dev", "--replay", "--out", str(out),
        "--cache-dir", str(tmp_path / "none_llm"), "--b1-cache-dir", str(tmp_path / "none_b1"),
    ]  # fmt: skip
    assert main(argv, settings=_settings(), out=stream) == 0

    config = json.loads((out / "config.json").read_text(encoding="utf-8"))
    assert config["cases"] == [f"case_{i:03d}" for i in range(1, 11)]
    assert set(config["skipped"]) == {"llm", "single_prompt"}
    assert config["heldout_lock_sha256"] == read_lock()["combined_sha256"]
    demo = json.loads((out / "demo" / "metrics.json").read_text(encoding="utf-8"))
    assert demo["accuracy"] == 1.0
    assert demo["citations"]["emitted_invalid"] == 0
    assert len(list((out / "keyword" / "per_case").glob("case_*.json"))) == 10
    per_case = json.loads((out / "keyword" / "per_case" / "case_003.json").read_text("utf-8"))
    assert per_case["group"] == "case_003"
    assert all("calculation" in f for f in per_case["findings"])

    report = (out / "report.md").read_text(encoding="utf-8")
    assert "| demo | 10 | 0 | 1.00 (60/60)" in report
    assert "## Error analysis" in report
    assert "skipped: no recorded responses" in report
    errors = json.loads((out / "errors.json").read_text(encoding="utf-8"))
    assert errors
    assert all(e["approach"] == "keyword" for e in errors)
    assert "llm: skipped" in stream.getvalue()


def test_partial_recordings_skip_the_approach(tmp_path: Path) -> None:
    cassettes = tmp_path / "cassettes"
    cassettes.mkdir()
    (cassettes / "unrelated.json").write_text("{}", encoding="utf-8")
    options = BatchOptions(
        split="dev",
        approaches=("llm",),
        llm=LLMOptions(
            model="claude-opus-5-5", effort="medium", cache_dir=cassettes, cache_mode=CacheMode.READ
        ),
    )
    cases = [load_case(d) for d in list_cases(CASES_DIR, "dev")[:2]]
    run = run_approach("llm", cases, options, POLICY)
    assert run.summary is None
    assert run.skipped is not None
    assert "missing for 2 of 2 cases" in run.skipped


@pytest.mark.parametrize("flags", [[], ["--allow-live"]])
def test_live_runs_need_both_flags(tmp_path: Path, flags: list[str]) -> None:
    argv = ["--approach", "single_prompt", "--cache-mode", "read_write", "--out", str(tmp_path)]
    assert main([*argv, *flags], settings=_settings(), out=io.StringIO()) == 2
    assert not (tmp_path / "report.md").exists()


def test_heldout_run_is_refused_when_labels_drift_from_the_lock(tmp_path: Path) -> None:
    lock = read_lock()
    lock["cases"]["case_011"] = "0" * 64
    bad = tmp_path / "lock.json"
    bad.write_text(json.dumps(lock), encoding="utf-8")
    argv = ["--split", "heldout", "--lock", str(bad), "--out", str(tmp_path / "out")]
    assert main(argv, settings=_settings(), out=io.StringIO()) == 2
    assert not (tmp_path / "out").exists()
