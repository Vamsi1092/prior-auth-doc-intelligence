"""The held-out labels are frozen (plan §8.9): any change must come with a new, committed lock."""

import json
import shutil
from pathlib import Path

from priorauth.eval.heldout import (
    LOCK_PATH,
    combined_hash,
    compute_lock,
    drift,
    labels_hash,
    read_lock,
    write_lock,
)
from priorauth.eval.pipeline import CASES_DIR, list_cases


def test_heldout_labels_match_the_committed_lock() -> None:
    """If this fails, a held-out label changed. Log why in docs/evaluation.md, then re-freeze
    with `uv run python -m priorauth.eval.heldout --write` and commit the lock."""
    assert drift(read_lock()) == []


def test_lock_covers_exactly_the_twenty_heldout_cases() -> None:
    lock = read_lock()
    heldout = [d.name for d in list_cases(CASES_DIR, "heldout")]
    assert sorted(lock["cases"]) == heldout
    assert lock["case_count"] == len(heldout) == 20
    assert not set(lock["cases"]) & {d.name for d in list_cases(CASES_DIR, "dev")}


def test_combined_hash_is_order_independent_and_matches() -> None:
    lock = read_lock()
    assert combined_hash(dict(reversed(lock["cases"].items()))) == lock["combined_sha256"]


def _copy_heldout(tmp_path: Path) -> Path:
    for case_dir in list_cases(CASES_DIR, "heldout"):
        target = tmp_path / case_dir.name
        target.mkdir(parents=True)
        shutil.copy(case_dir / "labels.json", target / "labels.json")
    return tmp_path


def test_a_changed_label_is_detected(tmp_path: Path) -> None:
    cases = _copy_heldout(tmp_path / "cases")
    lock = compute_lock(cases)
    labels_path = cases / "case_012" / "labels.json"
    labels = json.loads(labels_path.read_text(encoding="utf-8"))
    labels["expected_findings"]["NI.4"] = "supported"
    labels_path.write_text(json.dumps(labels), encoding="utf-8")

    assert drift(lock, cases) == ["case_012: labels.json changed since the freeze"]


def test_formatting_alone_does_not_change_the_hash(tmp_path: Path) -> None:
    cases = _copy_heldout(tmp_path / "cases")
    before = labels_hash(cases / "case_011")
    path = cases / "case_011" / "labels.json"
    path.write_text(path.read_text(encoding="utf-8").replace("\n", "\r\n"), encoding="utf-8")
    assert labels_hash(cases / "case_011") == before


def test_added_or_removed_cases_are_detected(tmp_path: Path) -> None:
    cases = _copy_heldout(tmp_path / "cases")
    lock = compute_lock(cases)
    shutil.rmtree(cases / "case_030")
    assert drift(lock, cases) == ["case_030: locked case is missing or no longer held-out"]


def test_write_lock_round_trips(tmp_path: Path) -> None:
    cases = _copy_heldout(tmp_path / "cases")
    written = write_lock(tmp_path / "lock.json", cases)
    assert read_lock(tmp_path / "lock.json") == written
    assert written["cases"] == read_lock(LOCK_PATH)["cases"]
