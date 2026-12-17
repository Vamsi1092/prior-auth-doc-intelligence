from hypothesis import given
from hypothesis import strategies as st

from priorauth.domain.canonical import canonicalize


def test_curly_quotes_become_straight() -> None:
    assert canonicalize("\u201cknee\u201d and \u2018left\u2019") == "\"knee\" and 'left'"


def test_dash_variants_become_hyphen() -> None:
    assert canonicalize("2\u20133 weeks \u2014 then \u2212 none") == "2-3 weeks - then - none"


def test_hyphenated_line_break_is_joined() -> None:
    assert canonicalize("home exer-\n  cise program") == "home exercise program"


def test_whitespace_is_collapsed_and_trimmed() -> None:
    assert canonicalize("  left\tknee \n\n pain\u00a0noted ") == "left knee pain noted"


def test_zero_width_characters_are_removed() -> None:
    assert canonicalize("kn\u200bee\ufeff") == "knee"


def test_nfkc_folds_compatibility_characters() -> None:
    # Full-width digits and the "fi" ligature are common in PDF text.
    assert canonicalize("\uff12\uff18 days of \ufb01tness") == "28 days of fitness"


@given(st.text())
def test_canonicalize_is_idempotent(text: str) -> None:
    once = canonicalize(text)
    assert canonicalize(once) == once


@given(st.text())
def test_output_has_no_runs_of_whitespace_or_curly_quotes(text: str) -> None:
    out = canonicalize(text)
    assert "  " not in out
    assert out == out.strip()
    assert not any(ch in out for ch in "\u201c\u201d\u2018\u2019\u2013\u2014")
