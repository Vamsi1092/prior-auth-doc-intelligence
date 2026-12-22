"""Markdown results and error analysis for a batch evaluation (plan §8.6, §8.7).

Pure functions: they take case results (and the labelled facts) and return text or data. The
batch runner (`eval/batch.py`) writes the files.

- **Results table:** every metric with its numerator and denominator; failures (extraction
  errors, skipped approaches) are listed, never dropped.
- **Error analysis (§8.7):** per-requirement confusion for each approach, per-scenario
  accuracy, and one line per mismatch with a category derived from the rule engine's
  calculation details and a comparison against the labelled facts:

  - extraction failure: the extractor raised (refusal, invalid output); nothing was read.
  - extraction miss: a labelled fact the requirement needs was not extracted.
  - validator rejection: an extraction miss in a case where the validator rejected quotes.
  - spurious fact: a fact with no matching label decided the status.
  - negation / temporal / laterality / date or duration / response / body site or modality
    error: a matched fact differs from its label in an attribute the requirement's predicate
    reads.
  - rule or configuration error: the facts match the labels but the status still differs
    (for `demo`: label error, since the labels themselves give another status).
  - judged directly: B1 (single prompt); statuses come from the model, no facts to inspect.

  When the expected status rests on a decisive labelled fact (supported, conflicting), missed
  or misread labels are checked first; otherwise the facts the rule assessed are checked first.
  Categories are a heuristic triage; the full calculation is in each per-case JSON.

A fact "matches" a label when they come from the same document, have the same fact type, and
their quotes overlap by containment or by at least half the shorter quote's characters (§8.6).
"""

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from priorauth.domain.enums import FactType, Status
from priorauth.domain.policy import Leaf, Policy
from priorauth.eval.metrics import STATUSES, Summary
from priorauth.eval.pipeline import CaseResult

_DECISIVE: Final = ("support", "contradict")
_ATTRIBUTE_CATEGORIES: Final = (
    ("negated", "negation error"),
    ("temporal_state", "temporal error"),
    ("laterality", "laterality error"),
    ("duration", "date or duration error"),
    ("event_date", "date or duration error"),
    ("date_stated", "date or duration error"),  # whether any date text was read at all
    ("response", "response error"),
    ("body_site", "body site or modality error"),
    ("imaging_modality", "body site or modality error"),
)
# The attributes each predicate reads: only these can explain a status difference.
_RELEVANT: Final[Mapping[str, frozenset[str]]] = {
    "fact_present": frozenset({"negated", "temporal_state", "response", "body_site"}),
    "explicit_duration_at_least": frozenset({"negated", "temporal_state", "duration"}),
    "event_within_days_before_request": frozenset(
        {"negated", "temporal_state", "event_date", "date_stated", "body_site", "imaging_modality"}
    ),
    "laterality_consistent": frozenset({"negated", "laterality", "body_site"}),
}


@dataclass(frozen=True)
class ApproachRun:
    """One approach over one split: its results, or why it was skipped."""

    approach: str
    results: tuple[CaseResult, ...] = ()
    summary: Summary | None = None
    skipped: str | None = None  # reason, when the approach did not run


@dataclass(frozen=True)
class ErrorItem:
    approach: str
    case_key: str
    scenario: str
    requirement: str
    expected: str
    predicted: str
    category: str
    detail: str

    def to_dict(self) -> dict[str, str]:
        return dict(self.__dict__)


# ------------------------------------------------------------------ formatting helpers


def fmt_ratio(numerator: int, denominator: int) -> str:
    if not denominator:
        return f"n/a ({numerator}/0)"
    return f"{numerator / denominator:.2f} ({numerator}/{denominator})"


def fmt(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"


# ------------------------------------------------------------------ fact matching


@dataclass(frozen=True)
class RequirementInfo:
    fact_types: frozenset[str]
    attributes: frozenset[str]  # the attributes its predicate reads


def requirement_info(policy: Policy) -> dict[str, RequirementInfo]:
    """Leaf id -> the fact types and attributes its predicate reads (from the policy)."""
    out: dict[str, RequirementInfo] = {}
    for node in policy.walk():
        if isinstance(node, Leaf):
            predicate: Any = node.predicate
            types = getattr(predicate, "fact_types", None) or [predicate.fact_type]
            out[node.id] = RequirementInfo(
                fact_types=frozenset(FactType(t).value for t in types),
                attributes=_RELEVANT.get(
                    predicate.name, frozenset(n for n, _ in _ATTRIBUTE_CATEGORIES)
                ),
            )
    return out


def _overlaps(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    shorter, longer = sorted((a, b), key=len)
    # Longest common substring length, bounded: enough for "at least half the characters".
    best = 0
    for i in range(len(shorter)):
        for j in range(i + best + 1, len(shorter) + 1):
            if shorter[i:j] in longer:
                best = j - i
            else:
                break
    return best * 2 >= len(shorter)


def match_label(fact: Mapping[str, Any], labels: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    """The labelled fact this predicted fact corresponds to, or an empty mapping."""
    for label in labels:
        if (
            label["file"] == fact.get("document_id")
            and label["label"]["fact_type"] == fact.get("fact_type")
            and _overlaps(str(label["quote"]), str(fact.get("quote", "")))
        ):
            return label
    return {}


def _attribute_difference(
    fact: Mapping[str, Any], label: Mapping[str, Any], relevant: frozenset[str]
) -> str | None:
    expected = {**label["label"], "date_stated": bool(label["label"].get("date_text"))}
    fact = {**fact, "date_stated": bool(fact.get("date_text"))}
    for name, category in _ATTRIBUTE_CATEGORIES:
        if name not in relevant:
            continue
        want = expected.get(name, False if name == "negated" else None)
        got = fact.get(name, False if name == "negated" else None)
        if name in ("temporal_state", "laterality"):
            want = want or "unknown"
            got = got or "unknown"
        if want != got:
            return f"{category}: {name} is {got!r}, label says {want!r}"
    return None


# ------------------------------------------------------------------ categorising one mismatch


def categorize(
    result: CaseResult,
    requirement: str,
    labels: Sequence[Mapping[str, Any]],
    info: RequirementInfo | None,
    approach: str,
) -> tuple[str, str]:
    """(category, detail) for one mismatched requirement of one case."""
    if result.error_code:
        return "extraction failure", f"{result.error_code}: nothing was read"
    finding = next((f for f in result.findings if f["requirement_id"] == requirement), None)
    if finding is None:
        return "rule or configuration error", "no finding for this requirement"
    if "calculation" not in finding:  # B1: the model judged the requirement itself
        rationale = str(finding.get("rationale") or "").strip()
        return "judged directly", rationale[:160] or "no rationale"
    calculation: Mapping[str, Any] = finding["calculation"]
    if calculation.get("rule") == "inherited_from_gate" or info is None:
        return "rule or configuration error", f"status inherited from {calculation.get('gate')}"

    expected_status = result.expected.get(requirement)
    assessed_ids = {str(a.get("fact_id")) for a in calculation.get("facts", [])}
    # When the expected status rests on a decisive labelled fact (supported, conflicting),
    # first ask whether that fact was missed or misread; otherwise first ask which predicted
    # fact pushed the status where it should not be.
    checks: tuple[_Check, ...] = (_check_labels, _check_assessed)
    if expected_status not in (Status.SUPPORTED.value, Status.CONFLICTING.value):
        checks = (_check_assessed, _check_labels)
    for check in checks:
        found = check(result, calculation, labels, info, assessed_ids)
        if found is not None:
            return found
    if approach == "demo":
        return "label error", "the labelled facts themselves give a different status"
    return "rule or configuration error", str(finding.get("explanation", ""))[:160]


_FILTERS: Final = frozenset({"body_site", "imaging_modality"})
_Check = Callable[
    [CaseResult, Mapping[str, Any], Sequence[Mapping[str, Any]], RequirementInfo, set[str]],
    tuple[str, str] | None,
]


def _check_assessed(
    result: CaseResult,
    calculation: Mapping[str, Any],
    labels: Sequence[Mapping[str, Any]],
    info: RequirementInfo,
    _assessed_ids: set[str],
) -> tuple[str, str] | None:
    """A fact the rule assessed that has no label (if it decided) or misreads its label."""
    facts_by_id = {str(f.get("fact_id")): f for f in result.facts}
    assessed = list(calculation.get("facts", []))
    ordered = [a for a in assessed if a.get("outcome") in _DECISIVE] + [
        a for a in assessed if a.get("outcome") not in _DECISIVE
    ]
    for assessment in ordered:
        fact_id = str(assessment.get("fact_id"))
        fact = facts_by_id.get(fact_id, {})
        label = match_label(fact, labels)
        if not label:
            if assessment.get("outcome") in _DECISIVE:
                return "spurious fact", (
                    f"{fact_id} ({assessment.get('reason')}) matches no labelled fact"
                )
            continue
        difference = _attribute_difference(fact, label, info.attributes)
        if difference:
            category, _, rest = difference.partition(": ")
            return category, f"{fact_id} vs label {label['marker']}: {rest}"
    return None


def _check_labels(
    result: CaseResult,
    _calculation: Mapping[str, Any],
    labels: Sequence[Mapping[str, Any]],
    info: RequirementInfo,
    assessed_ids: set[str],
) -> tuple[str, str] | None:
    """A labelled fact the requirement needs: never extracted, or misread. A matching fact the
    rule did not even consider is checked on the filter attributes (site, modality) first."""
    missing: list[str] = []
    for label in (lab for lab in labels if lab["label"]["fact_type"] in info.fact_types):
        matches = [f for f in result.facts if match_label(f, [label])]
        if not matches:
            missing.append(str(label["marker"]))
            continue
        for fact in matches:
            unassessed = str(fact.get("fact_id")) not in assessed_ids
            order = (
                (info.attributes & _FILTERS, info.attributes) if unassessed else (info.attributes,)
            )
            for attributes in order:
                difference = _attribute_difference(fact, label, attributes)
                if difference:
                    category, _, rest = difference.partition(": ")
                    return category, f"{fact.get('fact_id')} vs label {label['marker']}: {rest}"
    if not missing:
        return None
    rejected = result.citations.not_found + result.citations.invalid_reference
    if rejected:
        return "validator rejection", (
            f"label(s) {', '.join(missing)} not extracted; {rejected} quote(s) in this case "
            "were rejected by the citation validator"
        )
    return "extraction miss", f"label(s) {', '.join(missing)} not extracted"


def error_items(
    run: ApproachRun,
    labels_by_case: Mapping[str, Sequence[Mapping[str, Any]]],
    info: Mapping[str, RequirementInfo],
) -> list[ErrorItem]:
    items: list[ErrorItem] = []
    for result in run.results:
        for requirement, (expected, predicted) in result.mismatches.items():
            category, detail = categorize(
                result,
                requirement,
                labels_by_case.get(result.case_key, ()),
                info.get(requirement),
                run.approach,
            )
            items.append(
                ErrorItem(
                    approach=run.approach,
                    case_key=result.case_key,
                    scenario=result.scenario,
                    requirement=requirement,
                    expected=expected,
                    predicted=predicted,
                    category=category,
                    detail=detail,
                )
            )
    return items


# ------------------------------------------------------------------ tables


def per_requirement_confusion(results: Sequence[CaseResult]) -> dict[str, dict[str, int]]:
    """requirement -> {"correct", "total", and one "expected->predicted" key per error kind}."""
    table: dict[str, dict[str, int]] = {}
    for result in results:
        for requirement in sorted(result.expected):
            row = table.setdefault(requirement, {"correct": 0, "total": 0})
            expected = result.expected[requirement]
            predicted = result.predicted.get(requirement, "missing")
            row["total"] += 1
            if expected == predicted:
                row["correct"] += 1
            else:
                key = f"{expected}->{predicted}"
                row[key] = row.get(key, 0) + 1
    return dict(sorted(table.items()))


def per_scenario_accuracy(results: Sequence[CaseResult]) -> list[tuple[str, str, int, int]]:
    """(case, scenario, correct, total) per case."""
    return [
        (r.case_key, r.scenario, len(r.expected) - len(r.mismatches), len(r.expected))
        for r in results
    ]


def results_table(runs: Sequence[ApproachRun]) -> list[str]:
    lines = [
        "| Approach | Cases | Failed cases | Accuracy | Macro F1 | Supported precision "
        "| Gap recall | Gaps routed to review | Exact quotes | Emitted invalid |",
        "|---|---:|---:|---|---|---|---|---:|---|---:|",
    ]
    for run in runs:
        if run.summary is None:
            lines.append(f"| {run.approach} | - | - | skipped: {run.skipped} | | | | | | |")
            continue
        s = run.summary
        supported = s.per_status[Status.SUPPORTED.value]
        failed = sum(1 for r in run.results if r.error_code)
        c = s.citations
        lines.append(
            f"| {run.approach} | {len(run.results)} | {failed} "
            f"| {fmt_ratio(s.correct, s.total)} "
            f"| {fmt(s.macro_f1)} (over {len(s.macro_over)} statuses) "
            f"| {fmt_ratio(supported.tp, supported.tp + supported.fp)} "
            f"| {fmt_ratio(s.gap_flagged, s.gap_total)} "
            f"| {s.gap_routed_to_review}/{s.gap_total} "
            f"| {fmt_ratio(c.exact, c.total)} | {c.emitted_invalid}/{c.emitted} |"
        )
    return lines


def per_status_table(summary: Summary) -> list[str]:
    lines = [
        "| Status | Support | TP | FP | FN | Precision | Recall | F1 |",
        "|---|---:|---:|---:|---:|---|---|---|",
    ]
    for m in summary.per_status.values():
        lines.append(
            f"| {m.status} | {m.support} | {m.tp} | {m.fp} | {m.fn} "
            f"| {fmt_ratio(m.tp, m.tp + m.fp)} | {fmt_ratio(m.tp, m.tp + m.fn)} | {fmt(m.f1)} |"
        )
    unrepresented = ", ".join(summary.unrepresented) or "none"
    lines += ["", f"Statuses not in the reference set (excluded from macro F1): {unrepresented}."]
    return lines


def confusion_table(summary: Summary) -> list[str]:
    columns = [c for c in next(iter(summary.confusion.values())) if c]
    extra = sorted({p for row in summary.confusion.values() for p in row} - set(STATUSES) - {""})
    columns = [c for c in columns if c in STATUSES] + extra
    lines = [
        "| expected \\ predicted | " + " | ".join(columns) + " |",
        "|---|" + "---:|" * len(columns),
    ]
    for expected, row in summary.confusion.items():
        if sum(row.values()):
            lines.append(
                f"| {expected} | " + " | ".join(str(row.get(c, 0)) for c in columns) + " |"
            )
    return lines


# ------------------------------------------------------------------ the report


def render_report(
    *,
    split: str,
    date: str,
    runs: Sequence[ApproachRun],
    labels_by_case: Mapping[str, Sequence[Mapping[str, Any]]],
    policy: Policy,
    config: Mapping[str, Any],
) -> tuple[str, list[ErrorItem]]:
    """The Markdown report and every categorised error, for one split."""
    info = requirement_info(policy)
    ran = [r for r in runs if r.summary is not None]
    case_keys = sorted({r.case_key for run in ran for r in run.results})
    lines = [
        f"# Evaluation on the `{split}` split ({date})",
        "",
        f"{len(case_keys)} synthetic cases, leaf requirements only. Every approach ran on the "
        "same cases with the same policy; ratios show their numerator and denominator, and "
        "undefined ratios are `n/a`. Execution modes: "
        + ", ".join(
            f"`{r.approach}` = {config.get('modes', {}).get(r.approach, '?')}" for r in runs
        )
        + ".",
        "",
        "## Results",
        "",
        *results_table(runs),
        "",
        "- Accuracy: correct leaf statuses / all leaf statuses. Macro F1: mean F1 over the "
        "statuses present in the reference set. Supported precision: TP / predicted supported. "
        "Gap recall: reference `insufficient`/`not_found` predicted as either / all reference "
        "gaps; gaps predicted `needs_review` are counted separately as routed to review.",
        "- Exact quotes: model quotes the validator matched exactly / all quotes returned. "
        "Emitted invalid: emitted citations whose span does not reproduce the quote / emitted "
        "citations (must be 0).",
    ]
    skipped = [r for r in runs if r.summary is None]
    if skipped:
        lines += ["", "### Not run", ""]
        lines += [f"- `{r.approach}`: {r.skipped}" for r in skipped]

    all_errors: list[ErrorItem] = []
    for run in ran:
        if run.summary is None:  # pragma: no cover - `ran` holds only runs with a summary
            continue
        errors = error_items(run, labels_by_case, info)
        all_errors.extend(errors)
        failed = [r for r in run.results if r.error_code]
        lines += [
            "",
            f"## `{run.approach}`",
            "",
            *per_status_table(run.summary),
            "",
            "Confusion matrix (rows expected, columns predicted; empty rows omitted):",
            "",
            *confusion_table(run.summary),
        ]
        if failed:
            lines += ["", "Processing failures (included in every metric above):", ""]
            lines += [f"- {r.case_key}: {r.error_code} - {r.error_message}" for r in failed]

    lines += ["", "## Error analysis (plan §8.7)", ""]
    if not ran:
        lines.append("No approach ran.")
    for run in ran:
        lines += [f"### `{run.approach}`", "", "Per-requirement confusion:", ""]
        lines += [
            "| Requirement | Correct | Errors (expected->predicted: count) |",
            "|---|---|---|",
        ]
        for requirement, row in per_requirement_confusion(run.results).items():
            kinds = ", ".join(
                f"{k}: {v}" for k, v in sorted(row.items()) if k not in ("correct", "total")
            )
            lines.append(
                f"| {requirement} | {fmt_ratio(row['correct'], row['total'])} | {kinds or '-'} |"
            )
        lines += ["", "Per case:", "", "| Case | Scenario | Correct |", "|---|---|---|"]
        for case_key, scenario, correct, total in per_scenario_accuracy(run.results):
            lines.append(f"| {case_key} | {scenario} | {correct}/{total} |")
        errors = [e for e in all_errors if e.approach == run.approach]
        counts = Counter(e.category for e in errors)
        lines += [
            "",
            "Error categories: "
            + (", ".join(f"{k} {v}" for k, v in counts.most_common()) or "none")
            + ".",
            "",
        ]
        if errors:
            lines += [
                "| Case | Req. | Expected | Predicted | Category | Why |",
                "|---|---|---|---|---|---|",
            ]
            for e in errors:
                detail = e.detail.replace("|", "/").replace("\n", " ")
                lines.append(
                    f"| {e.case_key} | {e.requirement} | {e.expected} | {e.predicted} "
                    f"| {e.category} | {detail} |"
                )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n", all_errors
