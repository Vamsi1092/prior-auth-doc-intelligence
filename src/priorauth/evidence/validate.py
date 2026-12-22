"""Deterministic citation validation (plan §5.6).

The model only reads: it returns a fact with a segment ID and a verbatim quote. This module
checks that the cited segment exists, locates the quote in the segment's canonical text, and
computes the character offsets itself. Literal-value guards then drop any duration, date or
side that the quote does not actually state, so a value can never be inferred.

Pure: no I/O, no DB. Depends only on `priorauth.domain`.
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from difflib import SequenceMatcher
from typing import Final

from priorauth.domain.canonical import canonicalize
from priorauth.domain.enums import DurationUnit, Laterality, QuoteMatch, ValidationStatus
from priorauth.domain.facts import Duration, FactLLM

FUZZY_THRESHOLD: Final = 0.97
# A fuzzy window may differ in length from the quote by at most this fraction.
_LENGTH_TOLERANCE: Final = 0.10
# How many of the most promising regions get a full alignment in the fuzzy fallback.
_FUZZY_CANDIDATES: Final = 8

NOTE_DURATION: Final = "duration not stated in the quote"
NOTE_DATE_MISSING: Final = "event date not stated in the quote"
NOTE_DATE_FORMAT: Final = "event date format not recognised"
NOTE_DATE_MISMATCH: Final = "date text does not match the event date"
NOTE_LATERALITY: Final = "laterality not stated in the quote"


@dataclass(frozen=True)
class SegmentText:
    """The cited segment, already resolved by the caller."""

    segment_id: str
    document_id: str
    text: str  # canonical segment text


@dataclass(frozen=True)
class ValidationResult:
    status: ValidationStatus
    fact: FactLLM
    char_start: int | None
    char_end: int | None
    quote_match: QuoteMatch | None
    match_count: int
    ambiguity: tuple[str, ...]
    detail: str | None


@dataclass(frozen=True)
class QuoteStats:
    exact: int
    fuzzy: int
    not_found: int
    invalid_reference: int


# ---------------------------------------------------------------- public API


def validate_fact(fact: FactLLM, segment: SegmentText | None) -> ValidationResult:
    """Validate one fact against its cited segment (None = the reference did not resolve)."""
    if segment is None or segment.segment_id != fact.segment_id:
        return _rejected(
            fact,
            ValidationStatus.INVALID_REFERENCE,
            "The cited segment is not part of this run's documents.",
        )

    quote = canonicalize(fact.quote)
    if not quote:
        return _rejected(fact, ValidationStatus.QUOTE_NOT_FOUND, "The quote is empty.")

    text = segment.text
    start = text.find(quote)
    if start >= 0:
        match_count = _count_overlapping(text, quote, start)
        located = fact.model_copy(update={"quote": quote})
        return _found(located, start, start + len(quote), QuoteMatch.EXACT, match_count)

    window = _fuzzy_window(text, quote)
    if window is None:
        return _rejected(
            fact,
            ValidationStatus.QUOTE_NOT_FOUND,
            "The quote was not found in the cited segment.",
        )
    begin, end = window
    located = fact.model_copy(update={"quote": text[begin:end]})
    return _found(located, begin, end, QuoteMatch.FUZZY, 0)


def summarize(results: Iterable[ValidationResult]) -> QuoteStats:
    """Count exact, fuzzy, not-found and invalid-reference outcomes (metrics, plan §8.5)."""
    exact = fuzzy = not_found = invalid_reference = 0
    for result in results:
        if result.status is ValidationStatus.INVALID_REFERENCE:
            invalid_reference += 1
        elif result.status is ValidationStatus.QUOTE_NOT_FOUND:
            not_found += 1
        elif result.quote_match is QuoteMatch.EXACT:
            exact += 1
        elif result.quote_match is QuoteMatch.FUZZY:
            fuzzy += 1
    return QuoteStats(
        exact=exact, fuzzy=fuzzy, not_found=not_found, invalid_reference=invalid_reference
    )


# ---------------------------------------------------------------- result builders


def _rejected(fact: FactLLM, status: ValidationStatus, detail: str) -> ValidationResult:
    return ValidationResult(
        status=status,
        fact=fact,
        char_start=None,
        char_end=None,
        quote_match=None,
        match_count=0,
        ambiguity=(),
        detail=detail,
    )


def _found(
    fact: FactLLM, start: int, end: int, match: QuoteMatch, match_count: int
) -> ValidationResult:
    guarded, notes = _apply_guards(fact)
    return ValidationResult(
        status=ValidationStatus.VALID,
        fact=guarded,
        char_start=start,
        char_end=end,
        quote_match=match,
        match_count=match_count,
        ambiguity=notes,
        detail=None,
    )


def _count_overlapping(text: str, needle: str, first: int) -> int:
    count = 0
    position = first
    while position >= 0:
        count += 1
        position = text.find(needle, position + 1)
    return count


# ---------------------------------------------------------------- fuzzy fallback


def _fuzzy_window(text: str, quote: str) -> tuple[int, int] | None:
    """The best window of `text` with similarity >= threshold and a similar length, or None."""
    n = len(quote)
    if not text or n == 0:
        return None
    slack = max(1, int(n * _LENGTH_TOLERANCE))
    min_len, max_len = max(1, n - slack), n + slack
    if len(text) < min_len:
        return None

    starts = _candidate_starts(text, quote)
    matcher = SequenceMatcher(None, autojunk=False)
    matcher.set_seq2(quote)  # seq2 is cached, so the quote's index is built once

    best: tuple[float, int, int] | None = None  # (ratio, -start, -end) maximised
    for region_start in starts:
        lo = max(0, region_start - slack)
        hi = min(len(text), region_start + n + slack)
        for begin, end in _aligned_windows(text, quote, lo, hi):
            if not (min_len <= end - begin <= max_len):
                continue
            matcher.set_seq1(text[begin:end])
            if matcher.real_quick_ratio() < FUZZY_THRESHOLD:
                continue
            if matcher.quick_ratio() < FUZZY_THRESHOLD:
                continue
            ratio = matcher.ratio()
            if ratio < FUZZY_THRESHOLD:
                continue
            key = (ratio, -begin, -end)
            if best is None or key > best:
                best = key
    if best is None:
        return None
    return -best[1], -best[2]


def _candidate_starts(text: str, quote: str) -> list[int]:
    """Starts of the quote-length windows with the most characters in common with the quote.

    A sliding character count gives each window's multiset overlap (the numerator of
    `quick_ratio`) in O(1) per step, so the whole segment is scanned in linear time.
    """
    n = len(quote)
    need = Counter(quote)
    width = min(n, len(text))
    have: Counter[str] = Counter(text[:width])
    common = sum(min(c, need[ch]) for ch, c in have.items())
    # A window that could reach the threshold must share most of its characters with the quote.
    floor = FUZZY_THRESHOLD * n - 2 * max(1, int(n * _LENGTH_TOLERANCE))
    scored: list[tuple[int, int]] = []
    if common >= floor:
        scored.append((common, 0))
    for start in range(1, len(text) - width + 1):
        out_ch, in_ch = text[start - 1], text[start + width - 1]
        if have[out_ch] <= need[out_ch]:
            common -= 1
        have[out_ch] -= 1
        if have[in_ch] < need[in_ch]:
            common += 1
        have[in_ch] += 1
        if common >= floor:
            scored.append((common, start))
    scored.sort(key=lambda item: (-item[0], item[1]))
    # Keep the best few, skipping near-duplicate starts covered by the same region.
    chosen: list[int] = []
    for _, start in scored:
        if all(abs(start - c) > n // 4 for c in chosen):
            chosen.append(start)
        if len(chosen) >= _FUZZY_CANDIDATES:
            break
    return chosen


def _aligned_windows(text: str, quote: str, lo: int, hi: int) -> list[tuple[int, int]]:
    """Windows in text[lo:hi] aligned to the quote by its matching blocks, plus small nudges."""
    region = text[lo:hi]
    blocks = [
        b
        for b in SequenceMatcher(None, region, quote, autojunk=False).get_matching_blocks()
        if b.size
    ]
    if not blocks:
        return []
    first, last = blocks[0], blocks[-1]
    begin = lo + max(0, first.a - first.b)
    end = lo + min(len(region), last.a + last.size + (len(quote) - last.b - last.size))
    windows: list[tuple[int, int]] = []
    for db in (-1, 0, 1):
        for de in (-1, 0, 1):
            b, e = begin + db, end + de
            if 0 <= b < e <= len(text):
                windows.append((b, e))
    return windows


# ---------------------------------------------------------------- literal-value guards


def _apply_guards(fact: FactLLM) -> tuple[FactLLM, tuple[str, ...]]:
    quote = fact.quote
    update: dict[str, object] = {}
    notes: list[str] = []

    if fact.duration is not None and not _duration_stated(quote, fact.duration):
        update["duration"] = None
        update["duration_text"] = None
        notes.append(NOTE_DURATION)

    if fact.event_date is not None:
        note = _date_problem(quote, fact.date_text, fact.event_date)
        if note is not None:
            update["event_date"] = None
            notes.append(note)

    if fact.laterality is not Laterality.UNKNOWN and not _side_stated(quote, fact.laterality):
        update["laterality"] = Laterality.UNKNOWN
        notes.append(NOTE_LATERALITY)

    if not update:
        return fact, ()
    return fact.model_copy(update=update), tuple(notes)


_NUMBER_WORDS: Final = [
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
]
_UNIT_PATTERNS: Final = {
    DurationUnit.DAY: r"days?",
    DurationUnit.WEEK: r"weeks?|wks?",
    DurationUnit.MONTH: r"months?|mos?",
}


def _duration_stated(quote: str, duration: Duration) -> bool:
    """True when the quote states this number followed by this unit ("6 weeks", "6-wk")."""
    numbers = [rf"(?<![\d.]){duration.value}(?![\d.]\d)"]
    if 1 <= duration.value <= len(_NUMBER_WORDS):
        numbers.append(rf"\b{_NUMBER_WORDS[duration.value - 1]}")
    unit = _UNIT_PATTERNS[duration.unit]
    pattern = rf"(?:{'|'.join(numbers)})\s*-?\s*(?:{unit})\b"
    return re.search(pattern, quote, re.IGNORECASE) is not None


_MONTHS: Final = {
    name: number
    for number, names in enumerate(
        (
            ("january", "jan"),
            ("february", "feb"),
            ("march", "mar"),
            ("april", "apr"),
            ("may",),
            ("june", "jun"),
            ("july", "jul"),
            ("august", "aug"),
            ("september", "sep", "sept"),
            ("october", "oct"),
            ("november", "nov"),
            ("december", "dec"),
        ),
        start=1,
    )
    for name in names
}
_ISO = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_US = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
_MONTH_DAY_YEAR = re.compile(r"([A-Za-z]+)\.? (\d{1,2}),? (\d{4})")
_DAY_MONTH_YEAR = re.compile(r"(\d{1,2}) ([A-Za-z]+)\.?,? (\d{4})")


def parse_date_text(date_text: str) -> date | None:
    """Parse a stated date in one of the accepted formats, or None.

    Accepted: 2026-10-02 (ISO), 10/02/2026 and 10/2/2026 (US month/day/year),
    "October 2, 2026", "Oct 2, 2026", "2 October 2026", "1 Oct 2026". Anything else, including
    partial dates, is not a date. No locale is consulted.
    """
    text = canonicalize(date_text)
    try:
        if m := _ISO.fullmatch(text):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := _US.fullmatch(text):
            return date(int(m[3]), int(m[1]), int(m[2]))
        if (m := _MONTH_DAY_YEAR.fullmatch(text)) and m[1].lower() in _MONTHS:
            return date(int(m[3]), _MONTHS[m[1].lower()], int(m[2]))
        if (m := _DAY_MONTH_YEAR.fullmatch(text)) and m[2].lower() in _MONTHS:
            return date(int(m[3]), _MONTHS[m[2].lower()], int(m[1]))
    except ValueError:  # e.g. February 30
        return None
    return None


def _date_problem(quote: str, date_text: str | None, event_date: date) -> str | None:
    """None when the event date is stated in the quote; otherwise the ambiguity note."""
    stated = canonicalize(date_text or "")
    if not stated or stated.casefold() not in quote.casefold():
        return NOTE_DATE_MISSING
    parsed = parse_date_text(stated)
    if parsed is None:
        return NOTE_DATE_FORMAT
    if parsed != event_date:
        return NOTE_DATE_MISMATCH
    return None


_LEFT_WORD = re.compile(r"\b(?:left|lt)\b", re.IGNORECASE)
_RIGHT_WORD = re.compile(r"\b(?:right|rt)\b", re.IGNORECASE)
_BILATERAL_WORD = re.compile(r"\b(?:bilateral|bilat)\b", re.IGNORECASE)
# A standalone capital L or R ("L knee"); not part of "L4", "R/O" or a word.
_LEFT_LETTER = re.compile(r"(?<![\w/])L(?![\w/])")
_RIGHT_LETTER = re.compile(r"(?<![\w/])R(?![\w/])")


def _side_stated(quote: str, laterality: Laterality) -> bool:
    """True when the quote names the side the fact claims."""
    left = bool(_LEFT_WORD.search(quote) or _LEFT_LETTER.search(quote))
    right = bool(_RIGHT_WORD.search(quote) or _RIGHT_LETTER.search(quote))
    if laterality is Laterality.LEFT:
        return left
    if laterality is Laterality.RIGHT:
        return right
    if laterality is Laterality.BILATERAL:
        return bool(_BILATERAL_WORD.search(quote)) or (left and right)
    return True
