"""The UI's HTTP client against a mocked API (httpx.MockTransport): request shapes and errors."""

import json
from collections.abc import Callable

import httpx
import pytest

from client import ApiClient, ApiError, UploadFile, parse_error
from components import count_by_status, highlight_segment, is_leaf, is_valid_ref, status_label

Handler = Callable[[httpx.Request], httpx.Response]


def make(handler: Handler) -> ApiClient:
    return ApiClient("http://api.test", transport=httpx.MockTransport(handler))


def recorder() -> tuple[list[httpx.Request], Handler]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True, "items": [], "segments": []})

    return seen, handler


def test_create_case_posts_json_body() -> None:
    seen, handler = recorder()
    make(handler).create_case(
        synthetic_patient_ref="SYN-0101",
        procedure="knee_mri",
        laterality="left",
        request_date="2026-11-10",
        selected_pathway="non_injury_persistent_pain",
        policy_version_id="pv-1",
    )
    (request,) = seen
    assert request.method == "POST"
    assert request.url.path == "/cases"
    assert json.loads(request.content) == {
        "synthetic_patient_ref": "SYN-0101",
        "procedure": "knee_mri",
        "laterality": "left",
        "request_date": "2026-11-10",
        "selected_pathway": "non_injury_persistent_pain",
        "policy_version_id": "pv-1",
    }


def test_list_cases_sends_paging_params() -> None:
    seen, handler = recorder()
    make(handler).list_cases(limit=50, offset=10)
    assert seen[0].url.params == httpx.QueryParams({"limit": "50", "offset": "10"})


def test_upload_is_multipart_with_files_field() -> None:
    seen, handler = recorder()
    make(handler).upload_documents("c1", [UploadFile("a.txt", b"hello", "text/plain")])
    request = seen[0]
    assert request.url.path == "/cases/c1/documents"
    assert request.headers["content-type"].startswith("multipart/form-data")
    body = request.content
    assert b'name="files"; filename="a.txt"' in body
    assert b"hello" in body


def test_review_omits_absent_fields_and_sends_event_key() -> None:
    seen, handler = recorder()
    client = make(handler)
    client.create_review("f1", reviewer_ref="r", action="confirm", event_key="k1")
    client.create_review(
        "f1",
        reviewer_ref="r",
        action="override",
        event_key="k2",
        new_status="supported",
        reason="found it",
    )
    assert seen[0].url.path == "/findings/f1/reviews"
    assert json.loads(seen[0].content) == {
        "reviewer_ref": "r",
        "action": "confirm",
        "event_key": "k1",
    }
    assert json.loads(seen[1].content) == {
        "reviewer_ref": "r",
        "action": "override",
        "event_key": "k2",
        "new_status": "supported",
        "reason": "found it",
    }


def test_resume_and_start_run_shapes() -> None:
    seen, handler = recorder()
    client = make(handler)
    client.resume_run("r1", intent="finalize", idempotency_key="idem")
    client.start_run("c1", idempotency_key="start")
    client.start_run("c1")
    assert seen[0].url.path == "/runs/r1/resume"
    assert json.loads(seen[0].content) == {"intent": "finalize", "idempotency_key": "idem"}
    assert seen[1].url.path == "/cases/c1/runs"
    assert json.loads(seen[1].content) == {"idempotency_key": "start"}
    assert json.loads(seen[2].content) == {}


def test_report_params_skip_none() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, text="<html>report</html>")

    client = make(handler)
    assert client.get_report_html("r1") == "<html>report</html>"
    client.get_report_bytes("r1", fmt="json", cutoff=3, kind="reviewed")
    assert dict(seen[0].url.params) == {"format": "html"}
    assert dict(seen[1].url.params) == {"format": "json", "cutoff": "3", "kind": "reviewed"}


def test_api_error_body_is_parsed() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        body = {"error": {"code": "RUN_CONFLICT", "message": "Finalization was already requested"}}
        return httpx.Response(409, json=body)

    with pytest.raises(ApiError) as caught:
        make(handler).get_run("r1")
    assert (caught.value.status, caught.value.code) == (409, "RUN_CONFLICT")
    assert "already requested" in caught.value.message


def test_fastapi_validation_body_is_parsed() -> None:
    response = httpx.Response(
        422,
        json={"detail": [{"loc": ["body", "synthetic_patient_ref"], "msg": "bad", "type": "x"}]},
    )
    error = parse_error(response)
    assert (error.status, error.code) == (422, "VALIDATION_ERROR")
    assert error.message == "synthetic_patient_ref: bad"


def test_non_json_error_body() -> None:
    error = parse_error(httpx.Response(502, text="Bad gateway"))
    assert (error.status, error.code) == (502, "HTTP_502")


def test_unreachable_api_becomes_api_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ApiError) as caught:
        make(handler).health()
    assert (caught.value.status, caught.value.code) == (0, "API_UNREACHABLE")


def test_timeout_becomes_api_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(ApiError) as caught:
        make(handler).health()
    assert caught.value.code == "API_TIMEOUT"


# ---------------------------------------------------------------- pure component helpers


@pytest.mark.parametrize(
    ("kind", "value", "text"),
    [
        ("finding", "supported", "Supported"),
        ("finding", "not_found", "Not found"),
        ("finding", "needs_review", "Needs review"),
        ("run", "awaiting_review", "Awaiting review"),
        ("review", "reviewed_with_open_items", "Reviewed with open items"),
        ("finding", "brand_new", "Brand new"),
    ],
)
def test_status_label_always_has_icon_and_text(kind: str, value: str, text: str) -> None:
    label = status_label(kind, value)
    icon, _, rest = label.partition(" ")
    assert icon
    assert rest == text


def test_highlight_uses_offsets_and_escapes_html() -> None:
    text = "Pain <b>left</b> knee for 8 weeks."
    start = text.index("8 weeks")
    out = highlight_segment(text, "8 weeks", start, start + 7)
    assert "<mark" in out
    assert "<strong>8 weeks</strong></mark>" in out
    assert "&lt;b&gt;left&lt;/b&gt;" in out
    assert "<b>" not in out


def test_highlight_falls_back_to_quote_search_and_to_no_highlight() -> None:
    assert "<strong>knee</strong>" in highlight_segment("left knee", "knee", None, None)
    assert "<mark" not in highlight_segment("left knee", "elbow", 50, 60)


def test_ref_validation_mirrors_api() -> None:
    assert is_valid_ref("SYN-0101")
    assert not is_valid_ref("SYN-1")
    assert not is_valid_ref("PAT-0101")
    assert not is_valid_ref("syn-0101")


def test_counts_and_leaf_detection() -> None:
    counts = count_by_status(["supported", "supported", "not_found"])
    assert counts["supported"] == 2
    assert counts["conflicting"] == 0
    assert is_leaf({"calculation_details": {"kind": "leaf"}})
    assert not is_leaf({"calculation_details": {"kind": "group"}})
