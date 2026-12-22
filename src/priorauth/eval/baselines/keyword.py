"""B0: the keyword baseline (plan §8.3). No LLM.

Regex cues per fact type turn sentences into `FactLLM`s that quote the sentence verbatim, so
the baseline goes through the same validator and rule engine as the pipeline ("the same
evaluator semantics where possible"):

- symptoms: knee pain / swelling / stiffness words;
- conservative treatment: physical therapy, home exercise, NSAIDs, injections, bracing, with
  a literal "<number> <unit>" duration in the same sentence;
- treatment response: "not helped", "no improvement", "improved", "worse";
- imaging: X-ray / radiograph, with a literal date in the same sentence;
- NegEx-style negation: a cue ("no", "denies", "without", "never") shortly before the term,
  or "was never started" / "not done" after it;
- side words (left, right, L, R, lt, rt, bilateral);
- temporal state from cue words (planned / completed / ongoing / historical), else unknown.

It is deliberately simple and is not tuned on the labels.
"""

import hashlib
import re
import time
from collections.abc import Iterator
from typing import Any, Final

from priorauth.domain.enums import (
    DurationUnit,
    FactType,
    ImagingModality,
    Laterality,
    TemporalState,
    TreatmentKind,
    TreatmentResponse,
)
from priorauth.domain.facts import Duration, FactLLM
from priorauth.evidence.validate import parse_date_text
from priorauth.llm.base import ExtractionRequest, ExtractionResult
from priorauth.llm.cache import canonical_json

KEYWORD_MODEL_ID: Final = "keyword-baseline-v1"

_I: Final = re.IGNORECASE
_SENTENCE: Final = re.compile(r"[^.;!?]+[.;!?]?")
_KNEE: Final = re.compile(r"\bknee\b", _I)

_SYMPTOM: Final = re.compile(r"\b(pain|ache|aching|swelling|stiffness|instability)\b", _I)
_TREATMENTS: Final = (
    (
        re.compile(r"\bphysical therapy\b|\bPT\b|\bphysiotherapy\b", _I),
        TreatmentKind.PHYSICAL_THERAPY,
    ),
    (re.compile(r"\bhome exercise\b|\bHEP\b", _I), TreatmentKind.HOME_EXERCISE),
    (
        re.compile(r"\b(naproxen|ibuprofen|nsaids?|meloxicam|acetaminophen|diclofenac)\b", _I),
        TreatmentKind.MEDICATION,
    ),
    (re.compile(r"\binjections?\b", _I), TreatmentKind.INJECTION),
    (re.compile(r"\bbrac(e|ing)\b", _I), TreatmentKind.BRACING),
)
_RESPONSES: Final = (
    (
        re.compile(
            r"not helped|no improvement|not improved|no relief|without relief|"
            r"minimal (improvement|relief)|did not help|failed",
            _I,
        ),
        TreatmentResponse.NO_IMPROVEMENT,
    ),
    (re.compile(r"\bworse(ned|ning)?\b", _I), TreatmentResponse.WORSENED),
    (re.compile(r"\bimprov(ed|ement)\b|\bbetter\b", _I), TreatmentResponse.IMPROVED),
)
_XRAY: Final = re.compile(r"\bx-?rays?\b|\bradiographs?\b|\bXR\b", _I)
_INJURY: Final = re.compile(r"\b(fall|fell|twist(ed)?|injur(y|ed)|trauma)\b", _I)

_NEG_BEFORE: Final = re.compile(r"\b(no|not|denies|denied|without|never|negative for)\b", _I)
_NEG_AFTER: Final = re.compile(
    r"^\W*(was|were|has|had)?\s*(never|not)\s+(started|done|performed|completed|available)", _I
)
_NEG_WINDOW: Final = 40  # characters before the term

_DURATION: Final = re.compile(r"(?<![\d/.])(\d{1,3})\s*-?\s*(days?|weeks?|wks?|months?|mos?)\b", _I)
_UNITS: Final = {"d": DurationUnit.DAY, "w": DurationUnit.WEEK, "m": DurationUnit.MONTH}
_DATE: Final = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})\b")

_PLANNED: Final = re.compile(
    r"\b(plan|refer(ral|red)?|recommend(ed)?|will|schedul\w*|order(ed)?|request)\b", _I
)
_COMPLETED: Final = re.compile(
    r"\b(completed|discharged|finished|s/p|done|shows?|impression)\b", _I
)
_ONGOING: Final = re.compile(
    r"\b(ongoing|persistent|continu\w*|chronic|currently|c/o|reports?|presents?|taking|"
    r"for the past|x \d+)\b",
    _I,
)
_HISTORICAL: Final = re.compile(r"\b(history of|hx of|in (19|20)\d\d)\b", _I)

_LEFT_WORD: Final = re.compile(r"\b(left|lt)\b", _I)
_RIGHT_WORD: Final = re.compile(r"\b(right|rt)\b", _I)
_LEFT_LETTER: Final = re.compile(r"(?<![\w/])L(?![\w/])")  # "L knee", not "L4" or "R/O"
_RIGHT_LETTER: Final = re.compile(r"(?<![\w/])R(?![\w/])")
_BILATERAL: Final = re.compile(r"\b(bilateral|bilat)\b", _I)


def _sentences(text: str) -> Iterator[str]:
    for match in _SENTENCE.finditer(text):
        sentence = match.group(0).strip()
        if len(sentence) >= 3:
            yield sentence


def _laterality(sentence: str) -> Laterality:
    if _BILATERAL.search(sentence):
        return Laterality.BILATERAL
    left = bool(_LEFT_WORD.search(sentence) or _LEFT_LETTER.search(sentence))
    right = bool(_RIGHT_WORD.search(sentence) or _RIGHT_LETTER.search(sentence))
    if left and not right:
        return Laterality.LEFT
    if right and not left:
        return Laterality.RIGHT
    return Laterality.UNKNOWN


def _negated(sentence: str, start: int, end: int) -> bool:
    before = sentence[max(0, start - _NEG_WINDOW) : start]
    return bool(_NEG_BEFORE.search(before) or _NEG_AFTER.search(sentence[end:]))


def _temporal(sentence: str) -> TemporalState:
    if _HISTORICAL.search(sentence):
        return TemporalState.HISTORICAL
    if _COMPLETED.search(sentence):
        return TemporalState.COMPLETED
    if _ONGOING.search(sentence):
        return TemporalState.ONGOING
    if _PLANNED.search(sentence):
        return TemporalState.PLANNED
    return TemporalState.UNKNOWN


def _duration(sentence: str) -> tuple[str, Duration] | None:
    match = _DURATION.search(sentence)
    if match is None or int(match.group(1)) <= 0:
        return None
    unit = _UNITS[match.group(2)[0].lower()]
    return match.group(0), Duration(value=int(match.group(1)), unit=unit)


def _facts_in(marker: str, sentence: str) -> Iterator[FactLLM]:
    site = "knee" if _KNEE.search(sentence) else None
    side = _laterality(sentence)
    base: dict[str, Any] = {
        "segment_id": marker,
        "quote": sentence,
        "laterality": side,
        "body_site": site,
    }

    if site and (m := _SYMPTOM.search(sentence)):
        yield FactLLM(
            fact_type=FactType.SYMPTOM,
            description=f"knee {m.group(1).lower()}",
            negated=_negated(sentence, m.start(), m.end()),
            temporal_state=_temporal(sentence),
            **base,
        )
    for pattern, kind in _TREATMENTS:
        if m := pattern.search(sentence):
            found = _duration(sentence)
            yield FactLLM(
                fact_type=FactType.CONSERVATIVE_TREATMENT,
                description=kind.value.replace("_", " "),
                treatment_kind=kind,
                negated=_negated(sentence, m.start(), m.end()),
                temporal_state=_temporal(sentence),
                duration_text=found[0] if found else None,
                duration=found[1] if found else None,
                **base,
            )
            break
    for pattern, response in _RESPONSES:
        if pattern.search(sentence):
            yield FactLLM(
                fact_type=FactType.TREATMENT_RESPONSE,
                description=f"treatment response: {response.value}",
                response=response,
                temporal_state=TemporalState.COMPLETED,
                **base,
            )
            break
    if m := _XRAY.search(sentence):
        date_match = _DATE.search(sentence)
        parsed = parse_date_text(date_match.group(0)) if date_match else None
        yield FactLLM(
            fact_type=FactType.IMAGING_STUDY,
            description="knee radiograph" if site else "radiograph",
            imaging_modality=ImagingModality.XRAY,
            negated=_negated(sentence, m.start(), m.end()),
            temporal_state=TemporalState.PLANNED
            if _PLANNED.search(sentence)
            else _temporal(sentence),
            date_text=date_match.group(0) if date_match else None,
            event_date=parsed,
            **base,
        )
    if site and (m := _INJURY.search(sentence)):
        yield FactLLM(
            fact_type=FactType.INJURY_EVENT,
            description="knee injury",
            negated=_negated(sentence, m.start(), m.end()),
            temporal_state=TemporalState.HISTORICAL,
            **base,
        )


class KeywordExtractor:
    """`FactExtractor` for the keyword baseline: deterministic, free and offline."""

    def extract(self, request: ExtractionRequest) -> ExtractionResult:
        started = time.perf_counter()
        facts: list[FactLLM] = []
        if request.attempt == 0:  # regexes cannot correct themselves; no re-extraction
            for document in request.documents:
                for segment in document.segments:
                    for sentence in _sentences(segment.text):
                        facts.extend(_facts_in(segment.marker, sentence))
        payload = canonical_json(
            {
                "extractor": KEYWORD_MODEL_ID,
                "attempt": request.attempt,
                "documents": [d.sha256 for d in request.documents],
            }
        )
        return ExtractionResult(
            facts=tuple(facts),
            call_key=hashlib.sha256(payload.encode("utf-8")).hexdigest(),
            model_id=KEYWORD_MODEL_ID,
            prompt_version=None,
            usage={"input_tokens": 0, "output_tokens": 0},
            duration_ms=round((time.perf_counter() - started) * 1000),
        )
