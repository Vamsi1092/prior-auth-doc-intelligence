"""Evaluation CLI (plan §8, §8.9). Offline by default; a live LLM run needs two explicit flags.

    uv run python -m priorauth.eval.run_eval --split dev --approach demo keyword
    uv run python -m priorauth.eval.run_eval --split dev --approach llm   # replay only

Each approach writes `eval/results/<date>_<approach>/`: config.json, metrics.json,
per_case.json, per_case.csv, errors.md and report.md. With several approaches a
comparison table is printed and written next to them.

The `llm` approach replays recorded responses (cache mode `read`) and never calls the
provider unless `--allow-live` and `--confirm-cost` are both passed (`--cache-mode read_write`).
"""

import argparse
import csv
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from priorauth.config import Settings
from priorauth.domain.enums import Status
from priorauth.eval.baselines.keyword import KeywordExtractor
from priorauth.eval.metrics import Summary, summarize_results
from priorauth.eval.pipeline import (
    CASES_DIR,
    POLICY_PATH,
    CaseResult,
    list_cases,
    load_case,
    load_policy,
    run_case,
)
from priorauth.llm.anthropic import AnthropicExtractor
from priorauth.llm.base import FactExtractor
from priorauth.llm.cache import CacheMissError, CacheMode, ResponseCache
from priorauth.llm.demo import DemoExtractor
from priorauth.llm.factory import LLMConfigurationError, make_client
from priorauth.llm.prompts import DEFAULT_PROMPT_VERSION

APPROACHES: Final = ("demo", "keyword", "llm")
DEFAULT_CASSETTES: Final = Path("tests/cassettes/llm")
# Planning estimate per packet (plan §9.7, list prices as of 2026-11); FR-28 measures the rest.
_EST_USD_PER_PACKET: Final = {
    "claude-opus-5-5": 0.10,
    "claude-sonnet-5-5": 0.05,
    "claude-haiku-5-5": 0.003,
}


class EvalError(Exception):
    """A refused or impossible evaluation request (exit code 2)."""


@dataclass(frozen=True)
class LLMOptions:
    model: str
    effort: str
    cache_dir: Path
    cache_mode: CacheMode
    prompt_version: str = DEFAULT_PROMPT_VERSION
    max_tokens: int = 16_000
    max_chars_per_call: int = 60_000
    refusal_fallback: bool = True


def estimate_cost_usd(model: str, cases: int) -> float | None:
    per_packet = _EST_USD_PER_PACKET.get(model)
    return None if per_packet is None else round(per_packet * cases * 1.2, 2)  # +20% re-asks


def make_eval_extractor(
    approach: str,
    *,
    llm: LLMOptions | None = None,
    settings: Settings | None = None,
    allow_live: bool = False,
) -> FactExtractor:
    if approach == "demo":
        return DemoExtractor(CASES_DIR)
    if approach == "keyword":
        return KeywordExtractor()
    if approach != "llm" or llm is None:
        raise EvalError(f"Unknown approach {approach!r}.")
    client = None
    if llm.cache_mode is not CacheMode.READ:
        if not allow_live:
            raise EvalError(
                "A live LLM run costs money: pass --allow-live (and --confirm-cost) explicitly."
            )
        client = make_client(settings or Settings())
    return AnthropicExtractor(
        client,
        model=llm.model,
        effort=llm.effort,
        prompt_version=llm.prompt_version,
        max_tokens=llm.max_tokens,
        cache=ResponseCache(llm.cache_dir, llm.cache_mode),
        max_chars_per_call=llm.max_chars_per_call,
        refusal_fallback=llm.refusal_fallback,
    )


def evaluate_cases(
    extractor: FactExtractor,
    *,
    split: str = "dev",
    cases_dir: Path = CASES_DIR,
    policy_path: Path = POLICY_PATH,
) -> list[CaseResult]:
    policy = load_policy(policy_path)
    return [run_case(load_case(d), extractor, policy) for d in list_cases(cases_dir, split)]


# ------------------------------------------------------------------ reporting


def _fmt(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"


def report_markdown(
    approach: str, split: str, summary: Summary, results: Sequence[CaseResult]
) -> str:
    c = summary.citations
    lines = [
        f"# Evaluation: `{approach}` on the `{split}` split",
        "",
        f"{len(results)} cases, {summary.total} leaf requirements, {summary.correct} correct "
        f"(accuracy {_fmt(summary.accuracy)}). Synthetic data only.",
        "",
        "## Per-status metrics",
        "",
        "| Status | Support | TP | FP | FN | Precision | Recall | F1 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m in summary.per_status.values():
        lines.append(
            f"| {m.status} | {m.support} | {m.tp} | {m.fp} | {m.fn} | {_fmt(m.precision)} "
            f"| {_fmt(m.recall)} | {_fmt(m.f1)} |"
        )
    lines += [
        "",
        f"- Macro F1 over {', '.join(summary.macro_over) or 'nothing'}: "
        f"**{_fmt(summary.macro_f1)}** "
        f"(unrepresented: {', '.join(summary.unrepresented) or 'none'})",
        f"- Supported precision: {_fmt(summary.supported_precision)}",
        f"- Gap recall: {_fmt(summary.gap_recall)} ({summary.gap_flagged}/{summary.gap_total}); "
        f"routed to review: {summary.gap_routed_to_review}",
        "",
        "## Citations",
        "",
        "| Model quotes | Exact | Fuzzy | Not found | Invalid reference | Emitted "
        "| Emitted invalid |",
        "|---:|---:|---:|---:|---:|---:|---:|",
        f"| {c.total} | {c.exact} | {c.fuzzy} | {c.not_found} | {c.invalid_reference} "
        f"| {c.emitted} | {c.emitted_invalid} |",
        "",
        "## Confusion matrix (rows: expected, columns: predicted)",
        "",
    ]
    columns = list(next(iter(summary.confusion.values())).keys())
    lines.append("| expected \\ predicted | " + " | ".join(columns) + " |")
    lines.append("|---|" + "---:|" * len(columns))
    for expected, row in summary.confusion.items():
        lines.append(f"| {expected} | " + " | ".join(str(row[c]) for c in columns) + " |")
    lines += [
        "",
        "## Cases",
        "",
        "| Case | Scenario | Correct | Mismatches | Error |",
        "|---|---|---:|---|---|",
    ]
    for r in results:
        wrong = "; ".join(f"{k}: expected {e}, got {p}" for k, (e, p) in r.mismatches.items())
        right = len(r.expected) - len(r.mismatches)
        lines.append(
            f"| {r.case_key} | {r.scenario} | {right}/{len(r.expected)} | {wrong or '-'} "
            f"| {r.error_code or '-'} |"
        )
    return "\n".join(lines) + "\n"


def errors_markdown(results: Sequence[CaseResult]) -> str:
    lines = ["# Errors", "", "Each mismatch is listed for error analysis (plan §8.7).", ""]
    found = False
    for r in results:
        for requirement, (expected, predicted) in r.mismatches.items():
            found = True
            lines.append(f"- {r.case_key} / {requirement}: expected {expected}, got {predicted}")
        if r.error_code:
            found = True
            lines.append(f"- {r.case_key}: extraction failed with {r.error_code}")
    if not found:
        lines.append("No errors.")
    return "\n".join(lines) + "\n"


def write_results(
    out_dir: Path,
    *,
    approach: str,
    split: str,
    config: dict[str, Any],
    results: Sequence[CaseResult],
) -> Summary:
    summary = summarize_results(results)
    out_dir.mkdir(parents=True, exist_ok=True)

    def dump(name: str, value: Any) -> None:
        text = json.dumps(value, indent=2, sort_keys=True, default=str) + "\n"
        (out_dir / name).write_text(text, encoding="utf-8", newline="\n")

    dump("config.json", config)
    dump("metrics.json", summary.to_dict())
    dump("per_case.json", [r.to_dict() for r in results])
    with (out_dir / "per_case.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["case", "scenario", "requirement", "expected", "predicted", "correct"])
        for r in results:
            for requirement in sorted(r.expected):
                expected, predicted = r.expected[requirement], r.predicted.get(requirement, "")
                writer.writerow(
                    [
                        r.case_key,
                        r.scenario,
                        requirement,
                        expected,
                        predicted,
                        expected == predicted,
                    ]
                )
    (out_dir / "report.md").write_text(
        report_markdown(approach, split, summary, results), encoding="utf-8", newline="\n"
    )
    (out_dir / "errors.md").write_text(errors_markdown(results), encoding="utf-8", newline="\n")
    return summary


def comparison_markdown(split: str, summaries: dict[str, Summary]) -> str:
    lines = [
        f"# `{split}` split: approaches compared",
        "",
        "| Approach | Accuracy | Macro F1 | Supported precision | Gap recall | Routed to review "
        "| Exact quotes | Emitted invalid |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for approach, s in summaries.items():
        c = s.citations
        lines.append(
            f"| {approach} | {_fmt(s.accuracy)} | {_fmt(s.macro_f1)} "
            f"| {_fmt(s.supported_precision)} | {_fmt(s.gap_recall)} | {s.gap_routed_to_review} "
            f"| {c.exact}/{c.total} | {c.emitted_invalid} |"
        )
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ CLI


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="priorauth.eval.run_eval", description=__doc__.split("\n")[0]
    )
    parser.add_argument("--split", default="dev", help="dev | heldout | all (default: dev)")
    parser.add_argument("--approach", nargs="+", choices=APPROACHES, default=["demo"])
    parser.add_argument("--out", type=Path, help="output directory (one approach) or parent")
    parser.add_argument("--cases-dir", type=Path, default=CASES_DIR)
    parser.add_argument("--policy", type=Path, default=POLICY_PATH)
    parser.add_argument("--model", help="LLM model (default: LLM_MODEL)")
    parser.add_argument("--effort", help="LLM effort (default: LLM_EFFORT)")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CASSETTES)
    parser.add_argument("--cache-mode", choices=["read", "read_write"], default="read")
    parser.add_argument("--allow-live", action="store_true", help="permit paid provider calls")
    parser.add_argument("--confirm-cost", action="store_true", help="accept the printed estimate")
    return parser


def main(argv: Sequence[str] | None = None, *, settings: Settings | None = None) -> int:
    args = build_parser().parse_args(argv)
    out = sys.stdout
    try:
        return _run(args, settings, out)
    except (EvalError, LLMConfigurationError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2
    except CacheMissError as exc:
        sys.stderr.write(f"error: {exc.message}\n")
        return 2


def _run(args: argparse.Namespace, settings: Settings | None, out: Any) -> int:
    # Settings (and so `.env`) are only read when the LLM approach needs them.
    cfg = (settings or Settings()) if "llm" in args.approach else None
    llm = LLMOptions(
        model=args.model or (cfg.llm_model if cfg else "claude-opus-5-5"),
        effort=args.effort or (cfg.llm_effort if cfg else "medium"),
        cache_dir=args.cache_dir,
        cache_mode=CacheMode(args.cache_mode),
        max_tokens=cfg.llm_max_tokens if cfg else 16_000,
        max_chars_per_call=cfg.llm_max_chars_per_call if cfg else 60_000,
        refusal_fallback=cfg.llm_refusal_fallback if cfg else True,
    )
    cases = list_cases(args.cases_dir, args.split)
    if not cases:
        raise EvalError(f"No cases in split {args.split!r} under {args.cases_dir}.")
    live = "llm" in args.approach and llm.cache_mode is not CacheMode.READ
    if live:
        if not args.allow_live:
            raise EvalError("A live LLM run costs money: pass --allow-live explicitly.")
        estimate = estimate_cost_usd(llm.model, len(cases))
        out.write(
            f"Live run: {len(cases)} cases with {llm.model} (effort {llm.effort}); estimated "
            f"cost up to {'$' + format(estimate, '.2f') if estimate is not None else 'unknown'} "
            "(cached responses are free).\n"
        )
        if not args.confirm_cost:
            raise EvalError("Re-run with --confirm-cost to accept the estimate.")

    today = datetime.now(UTC).date().isoformat()
    summaries: dict[str, Summary] = {}
    for approach in args.approach:
        extractor = make_eval_extractor(approach, llm=llm, settings=cfg, allow_live=args.allow_live)
        results = evaluate_cases(
            extractor, split=args.split, cases_dir=args.cases_dir, policy_path=args.policy
        )
        if args.out is not None and len(args.approach) == 1:
            out_dir = args.out
        else:
            out_dir = (args.out or Path("eval/results")) / f"{today}_{approach}"
        config = {
            "approach": approach,
            "split": args.split,
            "date": today,
            "cases": [r.case_key for r in results],
            "execution_mode": "demo" if approach == "demo" else approach,
            "policy": str(args.policy.as_posix()),
            "statuses": [s.value for s in Status],
        }
        if approach == "llm":
            config["llm"] = {
                "provider": "anthropic",
                "model": llm.model,
                "effort": llm.effort,
                "prompt_version": llm.prompt_version,
                "cache_mode": llm.cache_mode.value,
                "replayed": all(c.cache_hit for r in results for c in r.calls),
                "models_served": sorted({c.model_id for r in results for c in r.calls}),
            }
        summary = write_results(
            out_dir, approach=approach, split=args.split, config=config, results=results
        )
        summaries[approach] = summary
        out.write(
            f"{approach}: accuracy {_fmt(summary.accuracy)}, macro F1 {_fmt(summary.macro_f1)} "
            f"-> {out_dir.as_posix()}\n"
        )
    if len(summaries) > 1:
        table = comparison_markdown(args.split, summaries)
        parent = args.out or Path("eval/results")
        parent.mkdir(parents=True, exist_ok=True)
        (parent / f"{today}_comparison.md").write_text(table, encoding="utf-8", newline="\n")
        out.write(table)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
