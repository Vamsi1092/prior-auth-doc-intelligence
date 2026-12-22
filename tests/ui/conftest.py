"""A fake API (httpx.MockTransport) with canned synthetic data, wired into the UI's client
factory so the Streamlit pages can be smoke-tested with AppTest without a server or DB."""

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

import client

UI_DIR = Path(__file__).parents[2] / "ui"
APP = str(UI_DIR / "Home.py")

POLICY_ID = "11111111-1111-1111-1111-111111111111"
PROPOSED_ID = "11111111-1111-1111-1111-222222222222"
CASE_ID = "22222222-2222-2222-2222-222222222222"
RUN_ID = "33333333-3333-3333-3333-333333333333"
DOC_ID = "44444444-4444-4444-4444-444444444444"
SEG_ID = "55555555-5555-5555-5555-555555555555"
FINDING_LEAF = "66666666-6666-6666-6666-666666666661"
FINDING_GAP = "66666666-6666-6666-6666-666666666662"
FINDING_GROUP = "66666666-6666-6666-6666-666666666663"
TS = "2026-12-20T10:00:00Z"
SEGMENT_TEXT = "Patient reports persistent left knee pain for 8 weeks <despite> rest."
QUOTE = "persistent left knee pain"

SUMMARY = {
    "id": POLICY_ID,
    "payer": "Demo Health Plan (fictional)",
    "policy_number": "DHP-RAD-014",
    "version": 1,
    "title": "Knee MRI (fictional demo)",
    "mode": "fictional_demo",
    "review_status": "confirmed",
    "config_hash": "a" * 64,
    "effective_date": "2026-01-01",
}
PROPOSED = {**SUMMARY, "id": PROPOSED_ID, "version": 2, "review_status": "proposed"}


def _node(key: str, node_type: str, children: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "id": f"node-{key}",
        "key": key,
        "node_type": node_type,
        "description": f"Description of {key}",
        "rule_config": {},
        "source_locator": {"section": "2.1"},
        "clarification_question": "Is there a note showing this?" if "." in key else None,
        "children": children or [],
    }


TREE = _node(
    "ROOT", "all", [_node("NI", "all", [_node("NI.1", "predicate"), _node("NI.2", "predicate")])]
)


def _detail(summary: dict[str, Any]) -> dict[str, Any]:
    return {
        **summary,
        "source_url": None,
        "retrieved_at": None,
        "source_hash": "b" * 64,
        "scope": {"procedure": "knee_mri"},
        "reviewer_ref": "seed:policy-maintainer"
        if summary["review_status"] == "confirmed"
        else None,
        "reviewed_at": TS if summary["review_status"] == "confirmed" else None,
        "requirements": TREE,
    }


CASE = {
    "id": CASE_ID,
    "synthetic_patient_ref": "SYN-0001",
    "procedure": "knee_mri",
    "laterality": "left",
    "request_date": "2026-11-10",
    "selected_pathway": "non_injury_persistent_pain",
    "scope_status": "supported",
    "policy_version_id": POLICY_ID,
    "created_at": TS,
}
DOCUMENT = {
    "id": DOC_ID,
    "case_id": CASE_ID,
    "original_filename": "01_progress_note.txt",
    "sha256": "c" * 64,
    "media_type": "text/plain",
    "size_bytes": 120,
    "page_count": 1,
    "processing_status": "processed",
    "error_code": None,
    "error_detail": None,
    "extraction_version": "1",
    "warnings": [],
    "created_at": TS,
}
RUN_SUMMARY = {
    "id": RUN_ID,
    "case_id": CASE_ID,
    "status": "awaiting_review",
    "review_status": "in_progress",
    "stage": "await_review",
    "execution_mode": "demo",
    "error_code": None,
    "created_at": TS,
    "started_at": TS,
    "completed_at": None,
}
EVIDENCE = {
    "fact_id": "f-1",
    "ref": "F1",
    "relationship": "supports",
    "quote": QUOTE,
    "document_id": DOC_ID,
    "filename": "01_progress_note.txt",
    "segment_id": SEG_ID,
    "page_number": 1,
    "char_start": SEGMENT_TEXT.index(QUOTE),
    "char_end": SEGMENT_TEXT.index(QUOTE) + len(QUOTE),
}


def _finding(fid: str, key: str, status: str, kind: str, evidence: list[Any]) -> dict[str, Any]:
    return {
        "id": fid,
        "requirement_key": key,
        "status": status,
        "explanation": f"Explanation for {key}.",
        "clarification_question": "Is there a note showing the treatment period?",
        "calculation_details": {"kind": kind},
        "evidence": evidence,
    }


RUN_DETAIL: dict[str, Any] = {
    **RUN_SUMMARY,
    "policy_version_id": POLICY_ID,
    "pipeline_version": "0.1.0",
    "config_hash": "d" * 64,
    "model_id": None,
    "prompt_version": None,
    "usage": {},
    "completeness": {},
    "error_detail": None,
    "stages": [
        {
            "id": 1,
            "stage": "validate_case",
            "event_type": "stage_started",
            "detail": {},
            "created_at": TS,
        }
    ],
    "manifest": [
        {
            "document_id": DOC_ID,
            "filename": "01_progress_note.txt",
            "sha256": "c" * 64,
            "processing_status": "processed",
            "error_code": None,
            "ordinal": 0,
        }
    ],
    "facts": [],
    "findings": [
        _finding(FINDING_GROUP, "NI", "insufficient", "group", []),
        _finding(FINDING_LEAF, "NI.1", "supported", "leaf", [EVIDENCE]),
        _finding(FINDING_GAP, "NI.2", "not_found", "leaf", []),
    ],
}
REVIEWS = {
    "run_id": RUN_ID,
    "run_status": "awaiting_review",
    "review_status": "in_progress",
    "cutoff_seq": 1,
    "actions": [
        {
            "id": "a-1",
            "seq": 1,
            "run_id": RUN_ID,
            "finding_id": FINDING_GAP,
            "reviewer_ref": "reviewer:demo",
            "action": "follow_up",
            "new_status": None,
            "reason": "Ask the clinic for the therapy log.",
            "event_key": "k-1",
            "created_at": TS,
        }
    ],
    "findings": [
        {
            "finding_id": fid,
            "requirement_key": key,
            "original_status": status,
            "effective_status": status,
            "review_marker": "follow_up" if fid == FINDING_GAP else "not_reviewed",
            "latest_action_seq": 1 if fid == FINDING_GAP else None,
            "open_follow_up": fid == FINDING_GAP,
            "open_item": fid == FINDING_GAP,
        }
        for fid, key, status in [
            (FINDING_GROUP, "NI", "insufficient"),
            (FINDING_LEAF, "NI.1", "supported"),
            (FINDING_GAP, "NI.2", "not_found"),
        ]
    ],
    "open_items": ["NI.2"],
}
SNAPSHOT = {
    "id": "s-1",
    "run_id": RUN_ID,
    "kind": "reviewed",
    "format": "html",
    "review_cutoff_seq": 1,
    "content_hash": "e" * 64,
    "storage_key": "reports/x.html",
    "pipeline_version": "0.1.0",
    "created_at": TS,
}
REPORT_HTML = "<html><body><h1>Synthetic report SYN-0001</h1><p>Open items: NI.2</p></body></html>"


class FakeApi:
    """Routes requests to canned responses and records every request."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        method, path = request.method, request.url.path
        routes: list[tuple[str, str, Any]] = [
            (
                "GET",
                r"/health",
                {
                    "status": "ok",
                    "api": "ok",
                    "database": "ok",
                    "version": "0.1.0",
                    "execution_mode": "demo",
                },
            ),
            ("GET", r"/policy-versions", [SUMMARY, PROPOSED]),
            ("GET", rf"/policy-versions/{POLICY_ID}", _detail(SUMMARY)),
            ("GET", rf"/policy-versions/{PROPOSED_ID}", _detail(PROPOSED)),
            (
                "POST",
                r"/policy-versions/[^/]+/review",
                _detail({**PROPOSED, "review_status": "confirmed"}),
            ),
            ("GET", r"/cases", {"items": [CASE], "total": 1, "limit": 100, "offset": 0}),
            ("POST", r"/cases", CASE),
            (
                "GET",
                rf"/cases/{CASE_ID}",
                {
                    **CASE,
                    "policy_version": SUMMARY,
                    "document_counts": {"total": 1, "processed": 1, "failed": 0},
                },
            ),
            ("GET", rf"/cases/{CASE_ID}/documents", [DOCUMENT]),
            ("GET", rf"/cases/{CASE_ID}/runs", [RUN_SUMMARY]),
            (
                "GET",
                rf"/documents/{DOC_ID}/segments",
                {
                    "document": DOCUMENT,
                    "segments": [
                        {
                            "id": SEG_ID,
                            "ordinal": 0,
                            "page_number": 1,
                            "section_label": None,
                            "text": SEGMENT_TEXT,
                            "doc_char_start": 0,
                            "doc_char_end": len(SEGMENT_TEXT),
                            "text_hash": "f" * 64,
                        }
                    ],
                },
            ),
            ("GET", rf"/runs/{RUN_ID}", RUN_DETAIL),
            ("GET", rf"/runs/{RUN_ID}/reviews", REVIEWS),
            (
                "GET",
                rf"/runs/{RUN_ID}/reports",
                [SNAPSHOT, {**SNAPSHOT, "id": "s-2", "format": "json"}],
            ),
        ]
        if method == "GET" and path == f"/runs/{RUN_ID}/report":
            if request.url.params.get("format") == "html":
                return httpx.Response(200, text=REPORT_HTML, headers={"content-type": "text/html"})
            return httpx.Response(200, json={"report_kind": "reviewed", "open_items": ["NI.2"]})
        for route_method, pattern, body in routes:
            if method == route_method and re.fullmatch(pattern, path):
                status = 201 if method == "POST" and path == "/cases" else 200
                return httpx.Response(
                    status, content=json.dumps(body), headers={"content-type": "application/json"}
                )
        return httpx.Response(
            404, json={"error": {"code": "NOT_FOUND", "message": f"{method} {path}"}}
        )


@pytest.fixture
def fake_api(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeApi]:
    fake = FakeApi()
    api_client = client.ApiClient("http://api.test", transport=httpx.MockTransport(fake))
    monkeypatch.setattr(client, "get_client", lambda: api_client)
    yield fake
    api_client.close()
