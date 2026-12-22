"""Freezing the held-out labels (plan §8.9, M8 acceptance criterion).

The lock file `fixtures/heldout.lock.json` records a SHA-256 for every held-out case's
`labels.json` and one combined hash over all of them. It is written once, committed, and only
then may the first held-out run happen. A test fails whenever a held-out label changes without
the lock being regenerated, so any later change is deliberate and visible in review.

Hashes are taken over canonical JSON (sorted keys, no whitespace), not raw bytes, so a
checkout that rewrites line endings cannot change them.

    uv run python -m priorauth.eval.heldout --write   # (re)freeze; commit the lock with a reason
    uv run python -m priorauth.eval.heldout           # check; exit 1 on drift
"""

import argparse
import hashlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

from priorauth.eval.pipeline import CASES_DIR, ROOT, list_cases

LOCK_PATH: Final = ROOT / "fixtures" / "heldout.lock.json"
LOCK_FORMAT: Final = 1


def labels_hash(case_dir: Path) -> str:
    data = json.loads((case_dir / "labels.json").read_text(encoding="utf-8"))
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def combined_hash(cases: dict[str, str]) -> str:
    joined = "\n".join(f"{key}:{digest}" for key, digest in sorted(cases.items()))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def compute_lock(cases_dir: Path = CASES_DIR) -> dict[str, Any]:
    cases = {d.name: labels_hash(d) for d in list_cases(cases_dir, "heldout")}
    return {
        "format": LOCK_FORMAT,
        "algorithm": "sha256 of canonical labels.json (sorted keys, compact separators)",
        "split": "heldout",
        "case_count": len(cases),
        "cases": cases,
        "combined_sha256": combined_hash(cases),
    }


def read_lock(path: Path = LOCK_PATH) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def write_lock(path: Path = LOCK_PATH, cases_dir: Path = CASES_DIR) -> dict[str, Any]:
    lock = compute_lock(cases_dir)
    path.write_text(
        json.dumps(lock, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    return lock


def drift(lock: dict[str, Any], cases_dir: Path = CASES_DIR) -> list[str]:
    """Human-readable differences between the lock and the current labels; empty when frozen."""
    current = compute_lock(cases_dir)
    problems: list[str] = []
    locked_cases: dict[str, str] = lock.get("cases", {})
    for key in sorted(set(locked_cases) | set(current["cases"])):
        before, now = locked_cases.get(key), current["cases"].get(key)
        if before is None:
            problems.append(f"{key}: held-out case is not in the lock")
        elif now is None:
            problems.append(f"{key}: locked case is missing or no longer held-out")
        elif before != now:
            problems.append(f"{key}: labels.json changed since the freeze")
    if combined_hash(locked_cases) != lock.get("combined_sha256"):
        problems.append("the lock's combined hash does not match its own case hashes")
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="priorauth.eval.heldout", description=__doc__)
    parser.add_argument("--write", action="store_true", help="(re)write the lock file")
    args = parser.parse_args(argv)
    if args.write:
        lock = write_lock()
        sys.stdout.write(f"Froze {lock['case_count']} held-out cases: {lock['combined_sha256']}\n")
        return 0
    problems = drift(read_lock())
    for problem in problems:
        sys.stderr.write(f"drift: {problem}\n")
    if not problems:
        sys.stdout.write(f"Held-out labels match the lock ({read_lock()['combined_sha256']}).\n")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
