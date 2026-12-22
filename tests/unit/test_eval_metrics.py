"""Evaluation metrics against a hand-computed confusion matrix (plan §8.6)."""

import pytest

from priorauth.eval.metrics import confusion_matrix, per_status, summarize_pairs
from priorauth.eval.pipeline import CitationStats

# expected -> predicted
PAIRS = [
    ("supported", "supported"),
    ("supported", "supported"),
    ("supported", "supported"),
    ("supported", "needs_review"),
    ("insufficient", "insufficient"),
    ("insufficient", "needs_review"),
    ("not_found", "insufficient"),
    ("conflicting", "supported"),
    ("needs_review", "needs_review"),
]


def test_confusion_matrix_counts_every_pair() -> None:
    matrix = confusion_matrix(PAIRS)
    assert matrix["supported"] == {
        "supported": 3,
        "insufficient": 0,
        "not_found": 0,
        "conflicting": 0,
        "needs_review": 1,
        "not_applicable": 0,
    }
    assert matrix["insufficient"]["insufficient"] == 1
    assert matrix["insufficient"]["needs_review"] == 1
    assert matrix["not_found"]["insufficient"] == 1
    assert matrix["conflicting"]["supported"] == 1
    assert matrix["needs_review"]["needs_review"] == 1
    assert sum(sum(row.values()) for row in matrix.values()) == len(PAIRS)


def test_per_status_precision_recall_f1() -> None:
    m = per_status(PAIRS)
    # supported: tp 3, fp 1 (conflicting), fn 1 (-> needs_review)
    assert (m["supported"].tp, m["supported"].fp, m["supported"].fn) == (3, 1, 1)
    assert m["supported"].precision == pytest.approx(0.75)
    assert m["supported"].recall == pytest.approx(0.75)
    assert m["supported"].f1 == pytest.approx(0.75)
    # insufficient: tp 1, fp 1 (not_found), fn 1
    assert m["insufficient"].f1 == pytest.approx(0.5)
    # not_found: never predicted -> precision undefined, recall 0, F1 0
    assert m["not_found"].precision is None
    assert m["not_found"].recall == 0
    assert m["not_found"].f1 == 0
    # needs_review: tp 1, fp 2, fn 0
    assert m["needs_review"].precision == pytest.approx(1 / 3)
    assert m["needs_review"].recall == 1
    assert m["needs_review"].f1 == pytest.approx(0.5)
    # not_applicable: absent everywhere -> all undefined
    assert m["not_applicable"].support == 0
    assert m["not_applicable"].f1 is None


def test_summary_macro_f1_gap_recall_and_routing() -> None:
    s = summarize_pairs(PAIRS)
    assert s.total == 9
    assert s.correct == 5
    assert s.accuracy == pytest.approx(5 / 9)
    assert s.macro_over == ("supported", "insufficient", "not_found", "conflicting", "needs_review")
    assert s.unrepresented == ("not_applicable",)
    assert s.macro_f1 == pytest.approx((0.75 + 0.5 + 0 + 0 + 0.5) / 5)
    assert s.supported_precision == pytest.approx(0.75)
    # gaps: insufficient x2, not_found x1; flagged when predicted as either gap status
    assert (s.gap_total, s.gap_flagged, s.gap_routed_to_review) == (3, 2, 1)
    assert s.gap_recall == pytest.approx(2 / 3)


def test_perfect_predictions_score_one() -> None:
    s = summarize_pairs([(e, e) for e, _ in PAIRS])
    assert s.macro_f1 == 1
    assert s.gap_recall == 1
    assert s.supported_precision == 1


def test_empty_input_has_undefined_ratios() -> None:
    s = summarize_pairs([])
    assert s.accuracy is None
    assert s.macro_f1 is None
    assert s.gap_recall is None


def test_citation_stats_carry_their_denominator() -> None:
    stats = CitationStats(exact=7, fuzzy=2, not_found=1, invalid_reference=1, emitted=9)
    data = summarize_pairs(PAIRS, stats).to_dict()["citations"]
    assert data["model_quotes"] == 11
    assert data["exact_rate"] == pytest.approx(7 / 11)
    assert data["emitted_invalid"] == 0
