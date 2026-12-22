"""Evaluation metrics (plan §8.5, §8.6), with their denominators.

- Per-status precision, recall, F1 and support over (expected, predicted) leaf statuses.
- Macro F1 over the statuses present in the reference set; unrepresented ones are listed.
- Supported precision; gap recall (a reference `insufficient`/`not_found` counts as flagged
  when predicted as either), with gaps predicted `needs_review` reported as routed to review.
- Citation statistics: exact / fuzzy / not found / invalid reference over all model quotes,
  and emitted citations that fail the recomputed span check (must be zero).

Undefined ratios (zero denominator) are `None`, never silently 0 or 1.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Final

from priorauth.domain.enums import Status
from priorauth.eval.pipeline import CaseResult, CitationStats

STATUSES: Final = tuple(s.value for s in Status)
GAPS: Final = (Status.INSUFFICIENT.value, Status.NOT_FOUND.value)

Pair = tuple[str, str]  # (expected, predicted)


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


@dataclass(frozen=True)
class StatusMetrics:
    status: str
    tp: int
    fp: int
    fn: int

    @property
    def support(self) -> int:
        return self.tp + self.fn

    @property
    def precision(self) -> float | None:
        return _ratio(self.tp, self.tp + self.fp)

    @property
    def recall(self) -> float | None:
        return _ratio(self.tp, self.tp + self.fn)

    @property
    def f1(self) -> float | None:
        if self.tp + self.fp + self.fn == 0:
            return None
        return 2 * self.tp / (2 * self.tp + self.fp + self.fn)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "support": self.support,
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "precision": self.precision,
            "recall": self.recall,
            "f1": self.f1,
        }


def pairs_of(results: Iterable[CaseResult]) -> list[Pair]:
    """Every (expected, predicted) leaf status, in case then requirement order."""
    pairs: list[Pair] = []
    for result in results:
        for requirement in sorted(result.expected):
            pairs.append((result.expected[requirement], result.predicted.get(requirement, "")))
    return pairs


def confusion_matrix(pairs: Sequence[Pair]) -> dict[str, dict[str, int]]:
    """expected -> predicted -> count, over every status (zeros included)."""
    labels = list(STATUSES) + sorted({p for _, p in pairs} - set(STATUSES))
    matrix = {e: dict.fromkeys(labels, 0) for e in STATUSES}
    for expected, predicted in pairs:
        matrix.setdefault(expected, dict.fromkeys(labels, 0))[predicted] += 1
    return matrix


def per_status(pairs: Sequence[Pair]) -> dict[str, StatusMetrics]:
    out: dict[str, StatusMetrics] = {}
    for status in STATUSES:
        tp = sum(1 for e, p in pairs if e == status and p == status)
        fp = sum(1 for e, p in pairs if e != status and p == status)
        fn = sum(1 for e, p in pairs if e == status and p != status)
        out[status] = StatusMetrics(status, tp, fp, fn)
    return out


@dataclass(frozen=True)
class Summary:
    total: int
    correct: int
    per_status: dict[str, StatusMetrics]
    macro_f1: float | None
    macro_over: tuple[str, ...]
    unrepresented: tuple[str, ...]
    supported_precision: float | None
    gap_total: int
    gap_flagged: int
    gap_routed_to_review: int
    confusion: dict[str, dict[str, int]]
    citations: CitationStats

    @property
    def accuracy(self) -> float | None:
        return _ratio(self.correct, self.total)

    @property
    def gap_recall(self) -> float | None:
        return _ratio(self.gap_flagged, self.gap_total)

    def to_dict(self) -> dict[str, Any]:
        c = self.citations
        return {
            "requirements": self.total,
            "correct": self.correct,
            "accuracy": self.accuracy,
            "per_status": {k: v.to_dict() for k, v in self.per_status.items()},
            "macro_f1": self.macro_f1,
            "macro_f1_over": list(self.macro_over),
            "unrepresented_statuses": list(self.unrepresented),
            "supported_precision": self.supported_precision,
            "gap_recall": self.gap_recall,
            "gap_total": self.gap_total,
            "gap_flagged": self.gap_flagged,
            "gap_routed_to_review": self.gap_routed_to_review,
            "confusion_matrix": self.confusion,
            "citations": {
                "model_quotes": c.total,
                "exact": c.exact,
                "fuzzy": c.fuzzy,
                "not_found": c.not_found,
                "invalid_reference": c.invalid_reference,
                "exact_rate": _ratio(c.exact, c.total),
                "emitted": c.emitted,
                "emitted_invalid": c.emitted_invalid,
            },
        }


def add_citations(stats: Iterable[CitationStats]) -> CitationStats:
    items = list(stats)
    return CitationStats(
        exact=sum(s.exact for s in items),
        fuzzy=sum(s.fuzzy for s in items),
        not_found=sum(s.not_found for s in items),
        invalid_reference=sum(s.invalid_reference for s in items),
        emitted=sum(s.emitted for s in items),
        emitted_invalid=sum(s.emitted_invalid for s in items),
    )


def summarize_pairs(pairs: Sequence[Pair], citations: CitationStats | None = None) -> Summary:
    metrics = per_status(pairs)
    present = tuple(s for s in STATUSES if metrics[s].support > 0)
    f1s = [metrics[s].f1 or 0.0 for s in present]
    gaps = [(e, p) for e, p in pairs if e in GAPS]
    return Summary(
        total=len(pairs),
        correct=sum(1 for e, p in pairs if e == p),
        per_status=metrics,
        macro_f1=sum(f1s) / len(f1s) if f1s else None,
        macro_over=present,
        unrepresented=tuple(s for s in STATUSES if s not in present),
        supported_precision=metrics[Status.SUPPORTED.value].precision,
        gap_total=len(gaps),
        gap_flagged=sum(1 for _, p in gaps if p in GAPS),
        gap_routed_to_review=sum(1 for _, p in gaps if p == Status.NEEDS_REVIEW.value),
        confusion=confusion_matrix(pairs),
        citations=citations or CitationStats(),
    )


def summarize_results(results: Sequence[CaseResult]) -> Summary:
    return summarize_pairs(pairs_of(results), add_citations(r.citations for r in results))
