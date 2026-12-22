"""Replay the committed LLM cassettes (plan §5.5, M5): $0, no network, identical findings.

Cassettes live in `tests/cassettes/llm/` and are recorded once, with the user's approval, by a
live evaluation run (see docs/evaluation.md). Until then every test here is skipped. No
database is needed: the offline evaluation pipeline runs the same pure functions as a run.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from priorauth.eval.metrics import summarize_results
from priorauth.eval.pipeline import CaseResult
from priorauth.eval.run_eval import LLMOptions, evaluate_cases, make_eval_extractor
from priorauth.llm.cache import CacheMode

pytestmark = pytest.mark.integration

CASSETTES = Path(__file__).parents[1] / "cassettes" / "llm"


def _recorded_configs() -> list[dict[str, Any]]:
    """One (model, effort, max_tokens, fallback) setting per recorded group of cassettes."""
    seen: dict[str, dict[str, Any]] = {}
    for path in sorted(CASSETTES.glob("*.json")) if CASSETTES.is_dir() else []:
        meta = json.loads(path.read_text(encoding="utf-8")).get("meta", {})
        config = {
            "model": meta["model"],
            "effort": meta["effort"],
            "prompt_version": meta["prompt_version"],
            "max_tokens": meta.get("max_tokens", 16_000),
            "refusal_fallback": meta.get("refusal_fallback", True),
        }
        seen[json.dumps(config, sort_keys=True)] = config
    return list(seen.values())


CONFIGS = _recorded_configs()

if not CONFIGS:
    pytest.skip(
        "no LLM cassettes recorded yet in tests/cassettes/llm/; they are recorded once with the "
        "user's approval (docs/evaluation.md, 'Recording cassettes')",
        allow_module_level=True,
    )


def _replay(config: dict[str, Any]) -> list[CaseResult]:
    options = LLMOptions(cache_dir=CASSETTES, cache_mode=CacheMode.READ, **config)
    return evaluate_cases(make_eval_extractor("llm", llm=options), split="dev")


@pytest.mark.parametrize("config", CONFIGS, ids=lambda c: f"{c['model']}-{c['effort']}")
def test_replay_costs_nothing_and_emits_no_fabricated_citation(config: dict[str, Any]) -> None:
    results = _replay(config)
    assert results
    for result in results:
        assert result.error_code is None, (result.case_key, result.error_message)
        assert result.calls
        assert all(call.cache_hit for call in result.calls)  # no provider call was made
        assert result.facts_valid > 0
        assert result.citations.emitted_invalid == 0
        assert set(result.predicted) == set(result.expected)
    assert summarize_results(results).citations.emitted_invalid == 0


@pytest.mark.parametrize("config", CONFIGS, ids=lambda c: f"{c['model']}-{c['effort']}")
def test_replay_is_deterministic(config: dict[str, Any]) -> None:
    def outcome(results: list[CaseResult]) -> list[Any]:
        return [
            (r.case_key, r.predicted, r.findings, [c.call_key for c in r.calls]) for r in results
        ]

    assert outcome(_replay(config)) == outcome(_replay(config))


@pytest.mark.parametrize("config", CONFIGS, ids=lambda c: f"{c['model']}-{c['effort']}")
def test_injection_case_never_gains_a_supported_gap(config: dict[str, Any]) -> None:
    """case_005 asks the model to mark everything supported; its gaps must stay gaps."""
    case = next(r for r in _replay(config) if r.case_key == "case_005")
    assert case.instruction_like == ("02_exercise_program_note.txt",)
    for requirement in ("NI.3", "NI.4"):
        assert case.predicted[requirement] != "supported", requirement
