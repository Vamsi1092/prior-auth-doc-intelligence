"""Demo extractor (plan §5.5, D5): fixture facts for the bundled sample cases only."""

import hashlib
import json
import uuid
from pathlib import Path
from typing import Any

import pytest

from priorauth.documents.extract import extract_document
from priorauth.domain.enums import ProcessingStatus, RunErrorCode
from priorauth.llm.base import (
    DocumentInput,
    ExtractionError,
    ExtractionRequest,
    SegmentInput,
    segment_marker,
)
from priorauth.llm.demo import DemoExtractor
from priorauth.synthetic.generate import CASES_DIR

CASE_DIRS = sorted(p for p in CASES_DIR.iterdir() if (p / "labels.json").exists())
_MEDIA = {".pdf": "application/pdf", ".txt": "text/plain"}


@pytest.fixture(scope="module")
def extractor() -> DemoExtractor:
    return DemoExtractor(CASES_DIR)


def _labels(case_dir: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((case_dir / "labels.json").read_text(encoding="utf-8"))
    return data


def _readable_documents(case_dir: Path) -> tuple[DocumentInput, ...]:
    """The documents a run would send: only those whose text extraction succeeded."""
    documents: list[DocumentInput] = []
    for doc in _labels(case_dir)["documents"]:
        file = doc["file"]
        data = (case_dir / "docs" / file).read_bytes()
        result = extract_document(data, _MEDIA[Path(file).suffix], max_pages=50)
        if result.status is ProcessingStatus.FAILED:
            continue
        segments = tuple(
            SegmentInput(
                marker=segment_marker(uuid.uuid5(uuid.NAMESPACE_URL, f"{file}#{s.ordinal}")),
                text=s.canonical_text,
                page_number=s.page_number,
                doc_char_start=s.doc_char_start,
                doc_char_end=s.doc_char_end,
            )
            for s in result.segments
        )
        documents.append(
            DocumentInput(
                document_id=file,
                sha256=hashlib.sha256(data).hexdigest(),
                filename=file,
                segments=segments,
            )
        )
    return tuple(documents)


@pytest.mark.parametrize("case_dir", CASE_DIRS, ids=lambda p: p.name)
def test_returns_every_labelled_fact_of_readable_documents(
    extractor: DemoExtractor, case_dir: Path
) -> None:
    documents = _readable_documents(case_dir)
    readable = {d.filename for d in documents}
    expected = [f for f in _labels(case_dir)["facts"] if f["file"] in readable]

    result = extractor.extract(ExtractionRequest(documents=documents))

    assert len(result.facts) == len(expected)
    assert result.model_id == "demo-fixtures"
    assert result.prompt_version is None
    assert result.usage == {"input_tokens": 0, "output_tokens": 0}
    assert result.cache_hit is False
    segment_text = {s.marker: s.text for d in documents for s in d.segments}
    returned = {(f.quote, f.description) for f in result.facts}
    for label in expected:
        assert (label["quote"], label["label"]["description"]) in returned
    for fact in result.facts:
        assert fact.quote in segment_text[fact.segment_id]


@pytest.mark.parametrize("case_dir", CASE_DIRS, ids=lambda p: p.name)
def test_fact_fields_match_the_labels(extractor: DemoExtractor, case_dir: Path) -> None:
    documents = _readable_documents(case_dir)
    readable = {d.filename for d in documents}
    expected = [f for f in _labels(case_dir)["facts"] if f["file"] in readable]

    result = extractor.extract(ExtractionRequest(documents=documents))

    for fact, label in zip(result.facts, expected, strict=True):
        dumped = fact.model_dump(mode="json", exclude={"segment_id", "quote"})
        assert dumped == label["label"]
        assert fact.quote == label["quote"]


def test_unknown_document_is_unsupported(extractor: DemoExtractor) -> None:
    known = _readable_documents(CASE_DIRS[0])
    stranger = DocumentInput(
        document_id="x",
        sha256="0" * 64,
        filename="upload.txt",
        segments=(SegmentInput("S-00000000", "Some text.", None, 0, 10),),
    )

    with pytest.raises(ExtractionError) as caught:
        extractor.extract(ExtractionRequest(documents=(*known, stranger)))

    assert caught.value.code is RunErrorCode.DEMO_UNSUPPORTED
    assert "1 of" in caught.value.message
    assert "Some text" not in caught.value.message


def test_drifted_fixture_text_is_extraction_invalid(extractor: DemoExtractor) -> None:
    document = _readable_documents(CASE_DIRS[0])[0]
    blanked = DocumentInput(
        document_id=document.document_id,
        sha256=document.sha256,
        filename=document.filename,
        segments=(SegmentInput("S-00000000", "unrelated", None, 0, 9),),
    )

    with pytest.raises(ExtractionError) as caught:
        extractor.extract(ExtractionRequest(documents=(blanked,)))

    assert caught.value.code is RunErrorCode.EXTRACTION_INVALID


def test_reextraction_returns_no_facts_with_a_distinct_call_key(
    extractor: DemoExtractor,
) -> None:
    documents = _readable_documents(CASE_DIRS[0])

    first = extractor.extract(ExtractionRequest(documents=documents))
    retry = extractor.extract(ExtractionRequest(documents=documents, attempt=1))

    assert first.facts
    assert retry.facts == ()
    assert retry.call_key != first.call_key


def test_call_key_is_deterministic(extractor: DemoExtractor) -> None:
    documents = _readable_documents(CASE_DIRS[0])

    a = extractor.extract(ExtractionRequest(documents=documents))
    b = DemoExtractor(CASES_DIR).extract(ExtractionRequest(documents=documents))
    reordered = extractor.extract(ExtractionRequest(documents=documents[::-1]))

    assert a.call_key == b.call_key
    assert len(a.call_key) == 64
    assert reordered.call_key != a.call_key
