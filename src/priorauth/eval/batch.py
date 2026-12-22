"""Batch evaluation: every approach over one split, one results folder (plan §8, M8).

    uv run python -m priorauth.eval.batch --split dev           # offline: demo + keyword
    uv run python -m priorauth.eval.batch --split dev --replay  # + llm, single_prompt (cassettes)
    uv run poe eval-replay                                      # published numbers, offline

Writes `eval/results/<date>_<split>/`:

- `config.json`: split, cases, approaches, execution modes, model settings, held-out lock hash
- `<approach>/per_case/<case>.json`: the full per-case result (predictions, findings with the
  rule engine's calculation details, validated facts, calls and token usage)
- `<approach>/metrics.json`, `<approach>/per_case.csv`
- `errors.json`: every mismatch with its error category (§8.7)
- `report.md`: the results table (every metric with its denominator; failures included) and
  the error analysis

Approaches: `demo` (labelled facts through the real validator and rules; checks the harness),
`keyword` (B0), `llm` (the pipeline with Claude) and `single_prompt` (B1). The two LLM
approaches run from the record/replay cache in `read` mode by default and never call the
provider; when no recording exists for an approach it is skipped with a note, and a partial
set of recordings skips it too, so numbers are never computed over a subset of cases. A live
run needs `--allow-live --confirm-cost` (the same guard as `run_eval`).

Protocol (§8.9): iterate on `dev`. A `heldout` run is refused unless the held-out labels match
the committed lock (`fixtures/heldout.lock.json`).
"""

import argparse
import csv
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, TextIO

from priorauth.config import Settings
from priorauth.domain.policy import Policy
from priorauth.eval.baselines.single_prompt import SinglePromptJudge
from priorauth.eval.heldout import LOCK_PATH, drift, read_lock
from priorauth.eval.metrics import summarize_results
from priorauth.eval.pipeline import (
    CASES_DIR,
    POLICY_PATH,
    CaseInputs,
    CaseResult,
    list_cases,
    load_case,
    load_policy,
    run_case,
)
from priorauth.eval.report import ApproachRun, render_report
from priorauth.eval.run_eval import (
    DEFAULT_CASSETTES,
    EvalError,
    LLMOptions,
    estimate_cost_usd,
    make_eval_extractor,
)
from priorauth.llm.cache import CacheMissError, CacheMode, ResponseCache
from priorauth.llm.factory import LLMConfigurationError, make_client

APPROACHES: Final = ("demo", "keyword", "llm", "single_prompt")
OFFLINE: Final = ("demo", "keyword")
LLM_APPROACHES: Final = ("llm", "single_prompt")
RESULTS_DIR: Final = Path("eval/results")
DEFAULT_B1_CASSETTES: Final = Path("tests/cassettes/single_prompt")

CaseRunner = Callable[[CaseInputs], CaseResult]


@dataclass(frozen=True)
class BatchOptions:
    split: str
    approaches: tuple[str, ...]
    llm: LLMOptions
    b1_cache_dir: Path = DEFAULT_B1_CASSETTES
    cases_dir: Path = CASES_DIR
    policy_path: Path = POLICY_PATH
    allow_live: bool = False
    lock_path: Path = LOCK_PATH


def _labels(case_dir: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((case_dir / "labels.json").read_text(encoding="utf-8"))
    return data


def _has_recordings(cache_dir: Path) -> bool:
    return cache_dir.is_dir() and any(cache_dir.glob("*.json"))


def _mode(approach: str, options: BatchOptions) -> str:
    if approach == "demo":
        return "demo (labelled facts, no model)"
    if approach == "keyword":
        return "keyword rules (no model)"
    replay = options.llm.cache_mode is CacheMode.READ
    return f"{'replay' if replay else 'live'} {options.llm.model} effort {options.llm.effort}"


def make_runner(
    approach: str, options: BatchOptions, policy: Policy, settings: Settings | None
) -> CaseRunner:
    """A function that evaluates one case with this approach."""
    if approach == "single_prompt":
        client = None
        if options.llm.cache_mode is not CacheMode.READ:
            if not options.allow_live:
                raise EvalError(
                    "A live LLM run costs money: pass --allow-live (and --confirm-cost) explicitly."
                )
            client = make_client(settings or Settings())
        judge = SinglePromptJudge(
            client,
            model=options.llm.model,
            effort=options.llm.effort,
            cache=ResponseCache(options.b1_cache_dir, options.llm.cache_mode),
            max_tokens=options.llm.max_tokens,
            refusal_fallback=options.llm.refusal_fallback,
        )
        return lambda inputs: judge.run_case(inputs, policy)
    extractor = make_eval_extractor(
        approach, llm=options.llm, settings=settings, allow_live=options.allow_live
    )
    return lambda inputs: run_case(inputs, extractor, policy)


def run_approach(
    approach: str,
    cases: Sequence[CaseInputs],
    options: BatchOptions,
    policy: Policy,
    settings: Settings | None = None,
) -> ApproachRun:
    if approach in LLM_APPROACHES and options.llm.cache_mode is CacheMode.READ:
        cache_dir = options.llm.cache_dir if approach == "llm" else options.b1_cache_dir
        if not _has_recordings(cache_dir):
            return ApproachRun(
                approach,
                skipped=f"no recorded responses in {cache_dir.as_posix()} (replay only; "
                "recording needs an approved live run, see docs/evaluation.md)",
            )
    runner = make_runner(approach, options, policy, settings)
    results: list[CaseResult] = []
    missing: list[str] = []
    for inputs in cases:
        try:
            result = runner(inputs)
        except CacheMissError:
            missing.append(inputs.case_key)
            continue
        results.append(replace(result, group=inputs.group))
    if missing:
        return ApproachRun(
            approach,
            skipped=f"recordings missing for {len(missing)} of {len(cases)} cases "
            f"({', '.join(missing)}); not reported on a subset",
        )
    return ApproachRun(approach, tuple(results), summarize_results(results))


# ------------------------------------------------------------------ writing


def _dump(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, indent=2, sort_keys=True, default=str) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def write_batch(
    out_dir: Path,
    *,
    runs: Sequence[ApproachRun],
    options: BatchOptions,
    policy: Policy,
    case_dirs: Sequence[Path],
    date: str,
) -> str:
    """Write every file; return the report text."""
    out_dir.mkdir(parents=True, exist_ok=True)
    labels_by_case = {d.name: _labels(d)["facts"] for d in case_dirs}
    config: dict[str, Any] = {
        "split": options.split,
        "date": date,
        "cases": [d.name for d in case_dirs],
        "approaches": list(options.approaches),
        "modes": {a: _mode(a, options) for a in options.approaches},
        "skipped": {r.approach: r.skipped for r in runs if r.skipped},
        "policy": options.policy_path.as_posix(),
        "synthetic_data_only": True,
    }
    if any(a in LLM_APPROACHES for a in options.approaches):
        config["llm"] = {
            "provider": "anthropic",
            "model": options.llm.model,
            "effort": options.llm.effort,
            "prompt_version": options.llm.prompt_version,
            "cache_mode": options.llm.cache_mode.value,
            "llm_cassettes": options.llm.cache_dir.as_posix(),
            "single_prompt_cassettes": options.b1_cache_dir.as_posix(),
        }
    if options.lock_path.is_file():
        config["heldout_lock_sha256"] = read_lock(options.lock_path).get("combined_sha256")
    _dump(out_dir / "config.json", config)

    for run in runs:
        if run.summary is None:
            continue
        folder = out_dir / run.approach
        _dump(folder / "metrics.json", run.summary.to_dict())
        for result in run.results:
            _dump(folder / "per_case" / f"{result.case_key}.json", result.to_dict())
        with (folder / "per_case.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(
                ["case", "group", "scenario", "requirement", "expected", "predicted", "correct"]
            )
            for r in run.results:
                for requirement in sorted(r.expected):
                    expected, predicted = r.expected[requirement], r.predicted.get(requirement, "")
                    writer.writerow(
                        [
                            r.case_key,
                            r.group,
                            r.scenario,
                            requirement,
                            expected,
                            predicted,
                            expected == predicted,
                        ]
                    )

    report, errors = render_report(
        split=options.split,
        date=date,
        runs=runs,
        labels_by_case=labels_by_case,
        policy=policy,
        config=config,
    )
    _dump(out_dir / "errors.json", [e.to_dict() for e in errors])
    (out_dir / "report.md").write_text(report, encoding="utf-8", newline="\n")
    return report


# ------------------------------------------------------------------ CLI


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="priorauth.eval.batch", description=__doc__.split("\n")[0]
    )
    parser.add_argument("--split", default="dev", choices=["dev", "heldout"])
    parser.add_argument(
        "--approach",
        nargs="+",
        choices=APPROACHES,
        help="default: demo keyword (+ llm single_prompt with --replay)",
    )
    parser.add_argument(
        "--replay", action="store_true", help="add llm and single_prompt, replay only"
    )
    parser.add_argument(
        "--out", type=Path, help="results folder (default eval/results/<date>_<split>)"
    )
    parser.add_argument("--cases-dir", type=Path, default=CASES_DIR)
    parser.add_argument("--policy", type=Path, default=POLICY_PATH)
    parser.add_argument("--model", default="claude-opus-5-5")
    parser.add_argument("--effort", default="medium")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CASSETTES)
    parser.add_argument("--b1-cache-dir", type=Path, default=DEFAULT_B1_CASSETTES)
    parser.add_argument("--cache-mode", choices=["read", "read_write"], default="read")
    parser.add_argument("--allow-live", action="store_true", help="permit paid provider calls")
    parser.add_argument("--confirm-cost", action="store_true", help="accept the printed estimate")
    parser.add_argument("--lock", type=Path, default=LOCK_PATH, help=argparse.SUPPRESS)
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    settings: Settings | None = None,
    out: TextIO | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    stream = out or sys.stdout
    try:
        return _run(args, settings, stream)
    except (EvalError, LLMConfigurationError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2


def _run(args: argparse.Namespace, settings: Settings | None, out: TextIO) -> int:
    approaches = tuple(args.approach or (OFFLINE + LLM_APPROACHES if args.replay else OFFLINE))
    cache_mode = CacheMode(args.cache_mode)
    live = cache_mode is not CacheMode.READ and any(a in LLM_APPROACHES for a in approaches)
    # Settings (and so `.env`) are read only for a live run; replay needs no credentials.
    cfg = (settings or Settings()) if live else settings
    options = BatchOptions(
        split=args.split,
        approaches=approaches,
        llm=LLMOptions(
            model=args.model,
            effort=args.effort,
            cache_dir=args.cache_dir,
            cache_mode=cache_mode,
        ),
        b1_cache_dir=args.b1_cache_dir,
        cases_dir=args.cases_dir,
        policy_path=args.policy,
        allow_live=args.allow_live,
        lock_path=args.lock,
    )
    if args.split == "heldout":
        if not args.lock.is_file():
            raise EvalError(
                "Held-out run refused: freeze the labels first (priorauth.eval.heldout --write)."
            )
        problems = drift(read_lock(args.lock), args.cases_dir)
        if problems:
            raise EvalError(
                "Held-out run refused: labels differ from the lock: " + "; ".join(problems)
            )

    case_dirs = list_cases(args.cases_dir, args.split)
    if not case_dirs:
        raise EvalError(f"No cases in split {args.split!r} under {args.cases_dir}.")
    if live:
        if not args.allow_live:
            raise EvalError("A live LLM run costs money: pass --allow-live explicitly.")
        calls = sum(1 for a in approaches if a in LLM_APPROACHES)
        estimate = estimate_cost_usd(options.llm.model, len(case_dirs) * calls)
        out.write(
            f"Live run: {len(case_dirs)} cases x {calls} LLM approach(es) with "
            f"{options.llm.model} (effort {options.llm.effort}); estimated cost up to "
            f"{'$' + format(estimate, '.2f') if estimate is not None else 'unknown'} "
            "(recorded responses are free).\n"
        )
        if not args.confirm_cost:
            raise EvalError("Re-run with --confirm-cost to accept the estimate.")

    policy = load_policy(args.policy)
    cases = [load_case(d) for d in case_dirs]
    runs = [run_approach(a, cases, options, policy, cfg) for a in approaches]
    date = datetime.now(UTC).date().isoformat()
    out_dir = args.out or RESULTS_DIR / f"{date}_{args.split}"
    write_batch(out_dir, runs=runs, options=options, policy=policy, case_dirs=case_dirs, date=date)
    for run in runs:
        if run.summary is None:
            out.write(f"{run.approach}: skipped - {run.skipped}\n")
        else:
            s = run.summary
            out.write(
                f"{run.approach}: {s.correct}/{s.total} correct, macro F1 "
                f"{'n/a' if s.macro_f1 is None else format(s.macro_f1, '.2f')}\n"
            )
    out.write(f"-> {out_dir.as_posix()}/report.md\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
