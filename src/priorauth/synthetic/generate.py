"""Deterministic fixture generator: spec.yaml -> docs/*.{txt,pdf} + labels.json.

Rendering is byte-for-byte reproducible (fixed PDF metadata, no new file IDs), so committed
fixtures keep stable SHA-256 hashes and `test_fixtures.py` can regenerate and compare.

Spans in labels.json are character offsets into `canonicalize(extract_text(file))`, i.e. the
same canonical text the evidence validator (M4) will search.
"""

import hashlib
import html
import io
import json
import shutil
from pathlib import Path
from typing import Any

import pymupdf
import yaml

from priorauth.domain.canonical import canonicalize
from priorauth.domain.facts import Fact
from priorauth.domain.rules import CaseContext
from priorauth.synthetic.spec import CaseMeta, CaseSpec, DocumentSpec, parse_markers

GENERATOR_VERSION = 1
CASES_DIR = Path(__file__).parents[3] / "fixtures" / "cases"

_PAGE = pymupdf.paper_rect("letter")
_BODY = pymupdf.Rect(54, 54, _PAGE.width - 54, _PAGE.height - 72)
_FIXED_DATE = "D:20261101000000Z"
_BANNER = "SYNTHETIC RECORD FOR SOFTWARE TESTING - NOT A REAL PATIENT"
_ORGANIZATION = {
    "clinic_note": "Maple Grove Family Medicine (fictional)",
    "letter": "Maple Grove Family Medicine (fictional)",
    "order": "Maple Grove Family Medicine (fictional)",
    "referral": "Maple Grove Family Medicine (fictional)",
    "therapy_note": "Riverbend Physical Therapy (fictional)",
    "imaging_report": "Lakeside Imaging Center (fictional)",
}
_CSS = "body {font-family: sans-serif; font-size: 10pt;} p {margin: 0 0 8pt 0;}"


def load_spec(case_dir: Path) -> CaseSpec:
    data = yaml.safe_load((case_dir / "spec.yaml").read_text(encoding="utf-8"))
    return CaseSpec.model_validate(data)


def compose_text(case: CaseMeta, doc: DocumentSpec, clean_body: str) -> str:
    """The full document text: letterhead, the body, and the synthetic-data banner."""
    when = doc.date.strftime("%m/%d/%Y") if doc.date else "not stated"
    header = (
        f"{_ORGANIZATION[doc.doc_type]}\n{doc.title}\n"
        f"Patient: {case.patient_ref}    Date of service: {when}"
    )
    return f"{header}\n\n{clean_body.strip()}\n\n{_BANNER}\n"


def _to_html(text: str) -> str:
    paragraphs = text.strip().split("\n\n")
    rendered = []
    for i, paragraph in enumerate(paragraphs):
        lines = "<br/>".join(html.escape(line) for line in paragraph.split("\n"))
        rendered.append(f"<p><b>{lines}</b></p>" if i == 0 else f"<p>{lines}</p>")
    return "".join(rendered)


def _finalize(doc: pymupdf.Document, title: str) -> bytes:
    doc.set_metadata(
        {
            "title": title,
            "author": "priorauth synthetic fixture generator",
            "producer": "priorauth",
            "creator": "priorauth",
            "creationDate": _FIXED_DATE,
            "modDate": _FIXED_DATE,
        }
    )
    data: bytes = doc.tobytes(garbage=4, deflate=True, no_new_id=True)
    return data


def render_pdf(text: str, title: str) -> bytes:
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    story = pymupdf.Story(_to_html(text), user_css=_CSS)
    more = True
    while more:
        device = writer.begin_page(_PAGE)
        more, _ = story.place(_BODY)
        story.draw(device)
        writer.end_page()
    writer.close()

    doc = pymupdf.open("pdf", buffer.getvalue())
    for number, page in enumerate(doc, start=1):
        page.insert_text((54, _PAGE.height - 40), f"Page {number} of {doc.page_count}", fontsize=8)
    return _finalize(doc, title)


def render_image_only_pdf(text: str, title: str) -> bytes:
    """A scanned-looking PDF: every page is a picture, so it has no extractable text."""
    source = pymupdf.open("pdf", render_pdf(text, title))
    out = pymupdf.open()
    for page in source:
        pixmap = page.get_pixmap(dpi=96, colorspace=pymupdf.csGRAY)
        target = out.new_page(width=page.rect.width, height=page.rect.height)
        target.insert_image(target.rect, pixmap=pixmap)
    return _finalize(out, title)


def extract_text(path: Path) -> str:
    """Plain text of a TXT or PDF file (PDF pages in reading order, joined by newlines)."""
    if path.suffix == ".txt":
        return path.read_text(encoding="utf-8")
    with pymupdf.open(path) as doc:
        return "\n".join(page.get_text("text", sort=True) for page in doc)


def generate_case(spec: CaseSpec, out_dir: Path) -> None:
    docs_dir = out_dir / "docs"
    if docs_dir.exists():
        shutil.rmtree(docs_dir)
    docs_dir.mkdir(parents=True)

    documents: list[dict[str, Any]] = []
    facts: list[dict[str, Any]] = []
    labels_by_marker = {f.marker: f for f in spec.facts}

    for doc in spec.documents:
        clean_body, markers = parse_markers(doc.body)
        text = compose_text(spec.case, doc, clean_body)
        path = docs_dir / doc.file
        if doc.format == "txt":
            path.write_bytes(text.encode("utf-8"))
        elif doc.format == "pdf":
            path.write_bytes(render_pdf(text, doc.title))
        else:
            path.write_bytes(render_image_only_pdf(text, doc.title))

        expected = spec.expected.documents[doc.file]
        documents.append(
            {
                "file": doc.file,
                "format": doc.format,
                "doc_type": doc.doc_type,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "expected_outcome": expected.outcome,
                "error_code": expected.error_code,
            }
        )

        canonical = canonicalize(extract_text(path))
        for marker_id, marker in markers.items():
            quote = canonicalize(marker.text)
            start = canonical.find(quote)
            if start < 0:
                raise ValueError(
                    f"{spec.case.case_key}: marker {marker_id} not found in {doc.file}"
                )
            label = labels_by_marker[marker_id]
            facts.append(
                {
                    "marker": marker_id,
                    "file": doc.file,
                    "quote": quote,
                    "span": [start, start + len(quote)],
                    "match_count": canonical.count(quote),
                    "label": label.model_dump(
                        mode="json", exclude={"marker", "segment_id", "quote"}
                    ),
                }
            )

    labels = {
        "generator_version": GENERATOR_VERSION,
        "case": spec.case.model_dump(mode="json"),
        "documents": documents,
        "facts": sorted(facts, key=lambda f: f["marker"]),
        "expected_findings": {k: v.status.value for k, v in spec.expected.findings.items()},
        "warnings": [w.model_dump(mode="json") for w in spec.expected.warnings],
    }
    (out_dir / "labels.json").write_text(
        json.dumps(labels, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )


def label_facts(spec: CaseSpec, labels: dict[str, Any]) -> list[Fact]:
    """The labelled facts as validated `Fact`s (what demo mode will feed the rule engine)."""
    del spec  # labels.json is self-contained; kept in the signature for symmetry with callers
    return [
        Fact.model_validate(
            {
                **item["label"],
                "fact_id": item["marker"],
                "document_id": item["file"],
                "segment_id": f"{item['file']}#{item['span'][0]}",
                "quote": item["quote"],
            }
        )
        for item in labels["facts"]
    ]


def case_context(spec: CaseSpec) -> CaseContext:
    return CaseContext(
        pathway=spec.case.pathway,
        laterality=spec.case.laterality,
        request_date=spec.case.request_date,
    )
