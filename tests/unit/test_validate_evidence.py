"""Evidence validator (plan §5.6): reference check, quote location, offsets, guards."""

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from priorauth.documents.extract import extract_document
from priorauth.domain.canonical import canonicalize
from priorauth.domain.enums import (
    DurationUnit,
    FactType,
    Laterality,
    ProcessingStatus,
    QuoteMatch,
    ValidationStatus,
)
from priorauth.domain.facts import Duration, FactLLM
from priorauth.evidence.validate import (
    NOTE_DATE_FORMAT,
    NOTE_DATE_MISMATCH,
    NOTE_DATE_MISSING,
    NOTE_DURATION,
    NOTE_LATERALITY,
    QuoteStats,
    SegmentText,
    parse_date_text,
    summarize,
    validate_fact,
)

CASES_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "cases"

TEXT = (
    "Patient reports ongoing left knee pain for approx. 3 months. "
    "Pt completed 6 weeks of PT with no meaningful improvement. "
    "XR KNEE LEFT 3 VIEWS, DATE OF EXAM: 10/14/2026. Continues to have L knee pain."
)


def _segment(text: str = TEXT, segment_id: str = "seg-1") -> SegmentText:
    return SegmentText(segment_id=segment_id, document_id="doc-1", text=text)


def _fact(quote: str, **fields: Any) -> FactLLM:
    data: dict[str, Any] = {
        "fact_type": FactType.SYMPTOM,
        "description": "test fact",
        "segment_id": "seg-1",
        "quote": quote,
    }
    data.update(fields)
    return FactLLM.model_validate(data)


# ---------------------------------------------------------------- location


def test_exact_match_offsets() -> None:
    quote = "Pt completed 6 weeks of PT"
    result = validate_fact(_fact(quote), _segment())
    assert result.status is ValidationStatus.VALID
    assert result.quote_match is QuoteMatch.EXACT
    assert result.match_count == 1
    assert result.char_start == TEXT.index(quote)
    assert result.char_start is not None
    assert result.char_end is not None
    assert TEXT[result.char_start : result.char_end] == result.fact.quote == quote
    assert result.ambiguity == ()
    assert result.detail is None


def test_multiple_hits_take_first_and_count() -> None:
    text = "L knee pain today. Later: L knee pain again. And L knee pain."
    result = validate_fact(_fact("L knee pain"), _segment(text))
    assert result.status is ValidationStatus.VALID
    assert result.char_start == 0
    assert result.char_end == len("L knee pain")
    assert result.match_count == 3


def test_typographic_differences_still_match_exactly() -> None:
    text = canonicalize('Pt said "it\u2019s worse" - over 2 weeks')
    quote = "Pt  said \u201cit\u2019s worse\u201d \u2014 over\n2 weeks"
    result = validate_fact(_fact(quote), _segment(text))
    assert result.status is ValidationStatus.VALID
    assert result.quote_match is QuoteMatch.EXACT
    assert result.fact.quote == canonicalize(quote)
    assert result.char_start is not None
    assert result.char_end is not None
    assert text[result.char_start : result.char_end] == result.fact.quote


def test_one_char_typo_is_fuzzy_and_stores_source_text() -> None:
    source = "Pt completed 6 weeks of PT with no meaningful improvement."
    quote = "Pt completed 6 weeks of PT with no meaningfull improvement."
    result = validate_fact(_fact(quote), _segment())
    assert result.status is ValidationStatus.VALID
    assert result.quote_match is QuoteMatch.FUZZY
    assert result.match_count == 0
    assert result.char_start is not None
    assert result.char_end is not None
    assert TEXT[result.char_start : result.char_end] == result.fact.quote
    assert result.fact.quote == source


def test_substituted_char_is_fuzzy() -> None:
    quote = "XR KNEE LEFT 3 VIEWS, DATE OF EXAN: 10/14/2026"
    result = validate_fact(_fact(quote), _segment())
    assert result.quote_match is QuoteMatch.FUZZY
    assert result.fact.quote == "XR KNEE LEFT 3 VIEWS, DATE OF EXAM: 10/14/2026"


def test_fuzzy_is_fast_on_a_long_segment() -> None:
    filler = " ".join(f"word{i} lorem ipsum dolor sit amet" for i in range(150))
    text = filler + " " + TEXT + " " + filler
    quote = "Pt completed 6 weeks of PT with no meaningfull improvement."
    result = validate_fact(_fact(quote), _segment(text))
    assert result.quote_match is QuoteMatch.FUZZY
    assert result.fact.quote == "Pt completed 6 weeks of PT with no meaningful improvement."


def test_unrelated_quote_is_not_found() -> None:
    result = validate_fact(_fact("patient underwent arthroscopic surgery in 2019"), _segment())
    assert result.status is ValidationStatus.QUOTE_NOT_FOUND
    assert result.char_start is None
    assert result.char_end is None
    assert result.quote_match is None
    assert result.detail


def test_whitespace_only_quote_is_not_found() -> None:
    result = validate_fact(_fact("   "), _segment())
    assert result.status is ValidationStatus.QUOTE_NOT_FOUND


def test_unresolved_segment_is_invalid_reference() -> None:
    result = validate_fact(_fact("L knee pain"), None)
    assert result.status is ValidationStatus.INVALID_REFERENCE
    assert result.char_start is None
    assert result.detail


def test_segment_for_another_id_is_invalid_reference() -> None:
    result = validate_fact(_fact("L knee pain"), _segment(segment_id="seg-other"))
    assert result.status is ValidationStatus.INVALID_REFERENCE


# ---------------------------------------------------------------- guards


@pytest.mark.parametrize(
    ("quote", "value", "unit"),
    [
        ("Pt completed 6 weeks of PT", 6, DurationUnit.WEEK),
        ("PT x4 wks completed", 4, DurationUnit.WEEK),
        ("a 6-week course of PT", 6, DurationUnit.WEEK),
        ("ibuprofen for the past two weeks", 2, DurationUnit.WEEK),
        ("pain for 3 mos", 3, DurationUnit.MONTH),
        ("rested for 10 days", 10, DurationUnit.DAY),
        ("Referral to physical therapy, 2x/wk for 6 weeks", 6, DurationUnit.WEEK),
    ],
)
def test_duration_guard_passes(quote: str, value: int, unit: DurationUnit) -> None:
    fact = _fact(quote, duration=Duration(value=value, unit=unit), duration_text="x")
    result = validate_fact(fact, _segment(quote))
    assert result.fact.duration == Duration(value=value, unit=unit)
    assert result.ambiguity == ()


@pytest.mark.parametrize(
    ("quote", "value", "unit"),
    [
        ("exercises for several weeks", 6, DurationUnit.WEEK),
        ("Pt completed 6 weeks of PT", 8, DurationUnit.WEEK),
        ("Pt completed 6 weeks of PT", 6, DurationUnit.MONTH),
        ("Referral to physical therapy, 2x/wk", 2, DurationUnit.WEEK),
        ("pain for 1.5 months", 5, DurationUnit.MONTH),
    ],
)
def test_duration_guard_fails(quote: str, value: int, unit: DurationUnit) -> None:
    fact = _fact(quote, duration=Duration(value=value, unit=unit), duration_text="x")
    result = validate_fact(fact, _segment(quote))
    assert result.status is ValidationStatus.VALID
    assert result.fact.duration is None
    assert result.fact.duration_text is None
    assert result.ambiguity == (NOTE_DURATION,)


@pytest.mark.parametrize(
    ("date_text", "expected"),
    [
        ("2026-10-02", date(2026, 10, 2)),
        ("10/02/2026", date(2026, 10, 2)),
        ("10/2/2026", date(2026, 10, 2)),
        ("October 2, 2026", date(2026, 10, 2)),
        ("Oct 2, 2026", date(2026, 10, 2)),
        ("oct. 2 2026", date(2026, 10, 2)),
        ("2 October 2026", date(2026, 10, 2)),
        ("1 Oct 2026", date(2026, 10, 1)),
        ("Sept 9, 2026", date(2026, 9, 9)),
    ],
)
def test_parse_date_text_accepts(date_text: str, expected: date) -> None:
    assert parse_date_text(date_text) == expected


@pytest.mark.parametrize(
    "date_text", ["a few weeks ago", "October 2026", "02/30/2026", "Smarch 2, 2026", "10-02-26"]
)
def test_parse_date_text_rejects(date_text: str) -> None:
    assert parse_date_text(date_text) is None


def test_date_guard_passes() -> None:
    quote = "XR KNEE LEFT 3 VIEWS, DATE OF EXAM: 10/14/2026"
    fact = _fact(quote, date_text="10/14/2026", event_date=date(2026, 10, 14))
    result = validate_fact(fact, _segment())
    assert result.fact.event_date == date(2026, 10, 14)
    assert result.ambiguity == ()


@pytest.mark.parametrize(
    ("date_text", "event_date", "note"),
    [
        (None, date(2026, 10, 14), NOTE_DATE_MISSING),
        ("", date(2026, 10, 14), NOTE_DATE_MISSING),
        ("10/15/2026", date(2026, 10, 15), NOTE_DATE_MISSING),
        ("10/14/2026", date(2026, 10, 15), NOTE_DATE_MISMATCH),
        ("DATE OF EXAM: 10/14/2026", date(2026, 10, 14), NOTE_DATE_FORMAT),
    ],
)
def test_date_guard_fails(date_text: str | None, event_date: date, note: str) -> None:
    quote = "XR KNEE LEFT 3 VIEWS, DATE OF EXAM: 10/14/2026"
    fact = _fact(quote, date_text=date_text, event_date=event_date)
    result = validate_fact(fact, _segment())
    assert result.status is ValidationStatus.VALID
    assert result.fact.event_date is None
    assert result.fact.date_text == date_text  # the stated text stays for the reviewer
    assert result.ambiguity == (note,)


def test_date_text_without_event_date_is_left_alone() -> None:
    quote = "Continues to have L knee pain"
    fact = _fact(quote, date_text="a few weeks ago", laterality=Laterality.LEFT)
    result = validate_fact(fact, _segment())
    assert result.fact == fact
    assert result.ambiguity == ()


@pytest.mark.parametrize(
    ("quote", "laterality"),
    [
        ("ongoing left knee pain", Laterality.LEFT),
        ("Continues to have L knee pain", Laterality.LEFT),
        ("XR KNEE LT, 3 VIEWS", Laterality.LEFT),
        ("Rt knee: trace effusion", Laterality.RIGHT),
        ("MRI RIGHT KNEE", Laterality.RIGHT),
        ("R knee swelling", Laterality.RIGHT),
        ("bilateral knee pain", Laterality.BILATERAL),
        ("Bilat knee pain", Laterality.BILATERAL),
        ("knee pain, left worse than right", Laterality.BILATERAL),
    ],
)
def test_laterality_guard_passes(quote: str, laterality: Laterality) -> None:
    result = validate_fact(_fact(quote, laterality=laterality), _segment(quote))
    assert result.fact.laterality is laterality
    assert result.ambiguity == ()


@pytest.mark.parametrize(
    ("quote", "laterality"),
    [
        ("persistent knee pain", Laterality.LEFT),
        ("l knee pain", Laterality.LEFT),  # lower-case single letter is not a side
        ("L4-L5 disc", Laterality.LEFT),
        ("R/O meniscal tear", Laterality.RIGHT),
        ("leftover swelling", Laterality.LEFT),
        ("ongoing left knee pain", Laterality.RIGHT),  # the quote names the other side
        ("ongoing left knee pain", Laterality.BILATERAL),
    ],
)
def test_laterality_guard_fails(quote: str, laterality: Laterality) -> None:
    result = validate_fact(_fact(quote, laterality=laterality), _segment(quote))
    assert result.status is ValidationStatus.VALID
    assert result.fact.laterality is Laterality.UNKNOWN
    assert result.ambiguity == (NOTE_LATERALITY,)


def test_guards_combine_and_fact_survives() -> None:
    quote = "Pt completed several weeks of PT"
    fact = _fact(
        quote,
        fact_type=FactType.CONSERVATIVE_TREATMENT,
        laterality=Laterality.LEFT,
        duration=Duration(value=6, unit=DurationUnit.WEEK),
        duration_text="6 weeks",
        date_text="10/14/2026",
        event_date=date(2026, 10, 14),
    )
    result = validate_fact(fact, _segment(quote))
    assert result.status is ValidationStatus.VALID
    assert result.ambiguity == (NOTE_DURATION, NOTE_DATE_MISSING, NOTE_LATERALITY)
    assert result.fact.duration is None
    assert result.fact.event_date is None
    assert result.fact.laterality is Laterality.UNKNOWN
    assert result.fact.fact_type is FactType.CONSERVATIVE_TREATMENT


def test_guards_skip_facts_not_found() -> None:
    fact = _fact("nothing like this", laterality=Laterality.LEFT)
    result = validate_fact(fact, _segment())
    assert result.fact == fact
    assert result.ambiguity == ()


# ---------------------------------------------------------------- summary


def test_summarize_counts() -> None:
    results = [
        validate_fact(_fact("L knee pain"), _segment()),
        validate_fact(_fact("Pt completed 6 weeks of PT"), _segment()),
        validate_fact(
            _fact("Pt completed 6 weeks of PT with no meaningfull improvement."), _segment()
        ),
        validate_fact(_fact("arthroscopic surgery in 2019 was uneventful"), _segment()),
        validate_fact(_fact("L knee pain"), None),
        validate_fact(_fact("L knee pain"), None),
    ]
    assert summarize(results) == QuoteStats(exact=2, fuzzy=1, not_found=1, invalid_reference=2)
    assert summarize([]) == QuoteStats(exact=0, fuzzy=0, not_found=0, invalid_reference=0)


# ---------------------------------------------------------------- property


@settings(max_examples=100, deadline=None)
@given(data=st.data())
def test_any_substring_validates_exactly(data: st.DataObject) -> None:
    raw = data.draw(st.text(alphabet=st.characters(codec="ascii"), min_size=20, max_size=400))
    text = canonicalize(raw)
    if len(text) < 20:
        return
    start = data.draw(st.integers(min_value=0, max_value=len(text) - 20))
    end = data.draw(st.integers(min_value=start + 20, max_value=len(text)))
    quote = text[start:end]
    if canonicalize(quote) != quote:  # a slice may start or end on a space
        return
    result = validate_fact(_fact(quote), _segment(text))
    assert result.status is ValidationStatus.VALID
    assert result.quote_match is QuoteMatch.EXACT
    assert result.char_start is not None
    assert result.char_end is not None
    assert text[result.char_start : result.char_end] == quote
    assert result.char_start <= start


# ---------------------------------------------------------------- fixtures


def _fixture_facts() -> list[tuple[str, dict[str, Any], str]]:
    rows: list[tuple[str, dict[str, Any], str]] = []
    for case_dir in sorted(p for p in CASES_DIR.iterdir() if (p / "labels.json").exists()):
        labels = json.loads((case_dir / "labels.json").read_text(encoding="utf-8"))
        for fact in labels["facts"]:
            rows.append((f"{case_dir.name}/{fact['marker']}", fact, case_dir.name))
    return rows


FIXTURE_FACTS = _fixture_facts()


def _document_text(case: str, file: str) -> str:
    path = CASES_DIR / case / "docs" / file
    media_type = "application/pdf" if path.suffix == ".pdf" else "text/plain"
    extracted = extract_document(path.read_bytes(), media_type)
    assert extracted.status is ProcessingStatus.PROCESSED
    return " ".join(s.canonical_text for s in extracted.segments)


def test_fixture_facts_exist() -> None:
    assert len(FIXTURE_FACTS) >= 20


@pytest.mark.parametrize(
    ("fact_id", "row", "case"), FIXTURE_FACTS, ids=[r[0] for r in FIXTURE_FACTS]
)
def test_every_fixture_fact_validates_exactly_without_weakening(
    fact_id: str, row: dict[str, Any], case: str
) -> None:
    fact = FactLLM.model_validate({**row["label"], "segment_id": "seg", "quote": row["quote"]})
    text = _document_text(case, row["file"])
    result = validate_fact(fact, SegmentText(segment_id="seg", document_id="doc", text=text))
    assert result.status is ValidationStatus.VALID, fact_id
    assert result.quote_match is QuoteMatch.EXACT, fact_id
    assert result.ambiguity == (), fact_id
    assert result.fact == fact.model_copy(update={"quote": canonicalize(row["quote"])}), fact_id
    assert result.char_start is not None
    assert result.char_end is not None
    assert text[result.char_start : result.char_end] == result.fact.quote
    assert [result.char_start, result.char_end] == row["span"], fact_id
    assert result.match_count == row["match_count"], fact_id
