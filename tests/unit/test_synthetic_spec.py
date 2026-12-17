"""The packet spec format: evidence markers and schema validation."""

import copy
from typing import Any

import pytest
from pydantic import ValidationError

from priorauth.synthetic.spec import CaseSpec, parse_markers


def test_markers_are_stripped_and_spans_recorded() -> None:
    text, markers = parse_markers("Pt has [[E1|ongoing L knee pain]] x3 mo. [[E2|PT x6 wks]].")

    assert text == "Pt has ongoing L knee pain x3 mo. PT x6 wks."
    assert markers["E1"].text == "ongoing L knee pain"
    assert text[markers["E1"].start : markers["E1"].end] == "ongoing L knee pain"
    assert text[markers["E2"].start : markers["E2"].end] == "PT x6 wks"


def test_marker_may_span_a_line_break() -> None:
    text, markers = parse_markers("a [[E1|left\nknee]] b")
    assert text == "a left\nknee b"
    assert markers["E1"].text == "left\nknee"


def test_duplicate_marker_ids_are_rejected() -> None:
    with pytest.raises(ValueError, match="duplicate marker 'E1'"):
        parse_markers("[[E1|a]] [[E1|b]]")


def test_unclosed_or_malformed_marker_is_rejected() -> None:
    with pytest.raises(ValueError, match="malformed marker"):
        parse_markers("text [[E1 no pipe]] more")


def _spec() -> dict[str, Any]:
    return {
        "case": {
            "case_key": "case_999",
            "patient_ref": "SYN-0999",
            "title": "Test",
            "scenario": "test",
            "pathway": "non_injury_persistent_pain",
            "laterality": "left",
            "request_date": "2026-11-01",
            "split": "dev",
        },
        "documents": [
            {
                "file": "01_note.txt",
                "format": "txt",
                "doc_type": "clinic_note",
                "title": "Office visit",
                "date": "2026-10-01",
                "body": "Pt reports [[E1|ongoing left knee pain]].",
            }
        ],
        "facts": [
            {
                "marker": "E1",
                "fact_type": "symptom",
                "description": "ongoing left knee pain",
                "body_site": "knee",
                "laterality": "left",
                "temporal_state": "ongoing",
            }
        ],
        "expected": {
            "documents": {"01_note.txt": {"outcome": "processed"}},
            "findings": {"NI.1": {"status": "supported", "why": "E1 documents current pain."}},
        },
    }


def test_valid_spec_parses() -> None:
    spec = CaseSpec.model_validate(_spec())
    assert spec.facts[0].marker == "E1"


def test_patient_ref_must_be_synthetic() -> None:
    data = _spec()
    data["case"]["patient_ref"] = "MRN-12345"
    with pytest.raises(ValidationError, match="patient_ref"):
        CaseSpec.model_validate(data)


def test_fact_must_reference_an_existing_marker() -> None:
    data = _spec()
    data["facts"][0]["marker"] = "E7"
    with pytest.raises(ValidationError, match="E7"):
        CaseSpec.model_validate(data)


def test_every_marker_must_be_labelled() -> None:
    data = _spec()
    data["documents"][0]["body"] += " [[E2|unlabelled]]"
    with pytest.raises(ValidationError, match="E2"):
        CaseSpec.model_validate(data)


def test_labels_cannot_set_quote_or_segment() -> None:
    data = _spec()
    data["facts"][0]["quote"] = "made up quote"
    with pytest.raises(ValidationError, match="quote"):
        CaseSpec.model_validate(data)


def test_fact_labels_use_the_extraction_schema() -> None:
    data = _spec()
    data["facts"][0]["temporal_state"] = "sometime"
    with pytest.raises(ValidationError, match="temporal_state"):
        CaseSpec.model_validate(data)


def test_expected_outcome_needed_for_every_document() -> None:
    data = _spec()
    data["expected"]["documents"] = {}
    with pytest.raises(ValidationError, match=r"01_note\.txt"):
        CaseSpec.model_validate(data)


def test_file_extension_must_match_format() -> None:
    data = copy.deepcopy(_spec())
    data["documents"][0]["format"] = "pdf"
    with pytest.raises(ValidationError, match="extension"):
        CaseSpec.model_validate(data)
