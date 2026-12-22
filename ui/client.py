"""Small typed HTTP client for the Prior Authorization API.

The UI talks to the API over HTTP only: nothing here imports `priorauth` or touches the
database. Every non-2xx response becomes an `ApiError` parsed from the API's
`{"error": {"code", "message"}}` body (or FastAPI's `{"detail": [...]}` validation body).
No secrets are sent or logged; the base URL comes from the `API_BASE_URL` environment variable.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import cache
from typing import Any, Literal

import httpx

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_TIMEOUT = httpx.Timeout(10.0, connect=3.0)
UPLOAD_TIMEOUT = httpx.Timeout(120.0, connect=3.0)

JSON = dict[str, Any]
ReportFormat = Literal["json", "html"]
ReportKind = Literal["original", "reviewed"]


class ApiError(Exception):
    """A failed API call: HTTP status (0 when the API was unreachable), error code, message."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(f"{code} ({status}): {message}")
        self.status = status
        self.code = code
        self.message = message


@dataclass(frozen=True)
class UploadFile:
    filename: str
    content: bytes
    media_type: str = "application/octet-stream"


def _validation_message(detail: Any) -> str:
    if not isinstance(detail, list):
        return str(detail)
    parts: list[str] = []
    for item in detail:
        if isinstance(item, dict):
            loc = ".".join(str(p) for p in item.get("loc", []) if p != "body")
            msg = str(item.get("msg", "invalid value"))
            parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts) or "Invalid request"


def parse_error(response: httpx.Response) -> ApiError:
    """Turn an error response into an ApiError without ever raising while parsing."""
    status = response.status_code
    try:
        body = response.json()
    except ValueError:
        return ApiError(status, f"HTTP_{status}", response.reason_phrase or "Request failed")
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict):
            code = str(error.get("code") or f"HTTP_{status}")
            return ApiError(status, code, str(error.get("message") or "Request failed"))
        if "detail" in body:
            code = "VALIDATION_ERROR" if status == 422 else f"HTTP_{status}"
            return ApiError(status, code, _validation_message(body["detail"]))
    return ApiError(status, f"HTTP_{status}", "Request failed")


class ApiClient:
    """One method per endpoint the UI uses. Returns decoded JSON (or text for HTML reports)."""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout: httpx.Timeout = DEFAULT_TIMEOUT,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._http = httpx.Client(base_url=self.base_url, timeout=timeout, transport=transport)

    # ------------------------------------------------------------ plumbing

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
        files: list[tuple[str, tuple[str, bytes, str]]] | None = None,
        timeout: httpx.Timeout | None = None,
    ) -> httpx.Response:
        clean = {k: v for k, v in (params or {}).items() if v is not None}
        try:
            response = self._http.request(
                method,
                path,
                params=clean or None,
                json=json,
                files=files,
                timeout=timeout or self._http.timeout,
            )
        except httpx.TimeoutException:
            raise ApiError(0, "API_TIMEOUT", "The API did not answer in time.") from None
        except httpx.TransportError:
            raise ApiError(
                0, "API_UNREACHABLE", f"Cannot reach the API at {self.base_url}. Is it running?"
            ) from None
        if response.is_error:
            raise parse_error(response)
        return response

    def _json(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self._request(method, path, **kwargs)
        try:
            return response.json()
        except ValueError:
            raise ApiError(response.status_code, "BAD_RESPONSE", "Expected JSON.") from None

    def close(self) -> None:
        self._http.close()

    # ------------------------------------------------------------ health

    def health(self) -> JSON:
        result: JSON = self._json("GET", "/health")
        return result

    # ------------------------------------------------------------ policies

    def list_policy_versions(self) -> list[JSON]:
        result: list[JSON] = self._json("GET", "/policy-versions")
        return result

    def get_policy_version(self, version_id: str) -> JSON:
        result: JSON = self._json("GET", f"/policy-versions/{version_id}")
        return result

    def review_policy_version(
        self, version_id: str, *, decision: Literal["confirm", "reject"], reviewer_ref: str
    ) -> JSON:
        body = {"decision": decision, "reviewer_ref": reviewer_ref}
        result: JSON = self._json("POST", f"/policy-versions/{version_id}/review", json=body)
        return result

    # ------------------------------------------------------------ cases and documents

    def create_case(
        self,
        *,
        synthetic_patient_ref: str,
        procedure: str,
        laterality: str,
        request_date: str,
        selected_pathway: str,
        policy_version_id: str,
    ) -> JSON:
        body = {
            "synthetic_patient_ref": synthetic_patient_ref,
            "procedure": procedure,
            "laterality": laterality,
            "request_date": request_date,
            "selected_pathway": selected_pathway,
            "policy_version_id": policy_version_id,
        }
        result: JSON = self._json("POST", "/cases", json=body)
        return result

    def list_cases(self, *, limit: int = 100, offset: int = 0) -> JSON:
        result: JSON = self._json("GET", "/cases", params={"limit": limit, "offset": offset})
        return result

    def get_case(self, case_id: str) -> JSON:
        result: JSON = self._json("GET", f"/cases/{case_id}")
        return result

    def upload_documents(self, case_id: str, files: list[UploadFile]) -> JSON:
        parts = [("files", (f.filename, f.content, f.media_type)) for f in files]
        result: JSON = self._json(
            "POST", f"/cases/{case_id}/documents", files=parts, timeout=UPLOAD_TIMEOUT
        )
        return result

    def list_documents(self, case_id: str) -> list[JSON]:
        result: list[JSON] = self._json("GET", f"/cases/{case_id}/documents")
        return result

    def get_segments(self, document_id: str) -> JSON:
        result: JSON = self._json("GET", f"/documents/{document_id}/segments")
        return result

    # ------------------------------------------------------------ runs

    def start_run(self, case_id: str, *, idempotency_key: str | None = None) -> JSON:
        body = {"idempotency_key": idempotency_key} if idempotency_key else {}
        result: JSON = self._json("POST", f"/cases/{case_id}/runs", json=body)
        return result

    def list_runs(self, case_id: str) -> list[JSON]:
        result: list[JSON] = self._json("GET", f"/cases/{case_id}/runs")
        return result

    def get_run(self, run_id: str) -> JSON:
        result: JSON = self._json("GET", f"/runs/{run_id}")
        return result

    # ------------------------------------------------------------ review

    def create_review(
        self,
        finding_id: str,
        *,
        reviewer_ref: str,
        action: Literal["confirm", "override", "follow_up"],
        event_key: str,
        new_status: str | None = None,
        reason: str | None = None,
    ) -> JSON:
        body: JSON = {"reviewer_ref": reviewer_ref, "action": action, "event_key": event_key}
        if new_status is not None:
            body["new_status"] = new_status
        if reason is not None:
            body["reason"] = reason
        result: JSON = self._json("POST", f"/findings/{finding_id}/reviews", json=body)
        return result

    def list_reviews(self, run_id: str) -> JSON:
        result: JSON = self._json("GET", f"/runs/{run_id}/reviews")
        return result

    def resume_run(
        self,
        run_id: str,
        *,
        intent: Literal["finalize", "cancel"],
        idempotency_key: str,
        requested_by: str | None = None,
    ) -> JSON:
        body: JSON = {"intent": intent, "idempotency_key": idempotency_key}
        if requested_by:
            body["requested_by"] = requested_by
        result: JSON = self._json("POST", f"/runs/{run_id}/resume", json=body)
        return result

    # ------------------------------------------------------------ reports

    def list_reports(self, run_id: str) -> list[JSON]:
        result: list[JSON] = self._json("GET", f"/runs/{run_id}/reports")
        return result

    def get_report_bytes(
        self,
        run_id: str,
        *,
        fmt: ReportFormat,
        cutoff: int | None = None,
        kind: ReportKind | None = None,
    ) -> bytes:
        params = {"format": fmt, "cutoff": cutoff, "kind": kind}
        return self._request("GET", f"/runs/{run_id}/report", params=params).content

    def get_report_json(
        self, run_id: str, *, cutoff: int | None = None, kind: ReportKind | None = None
    ) -> JSON:
        params = {"format": "json", "cutoff": cutoff, "kind": kind}
        result: JSON = self._json("GET", f"/runs/{run_id}/report", params=params)
        return result

    def get_report_html(
        self, run_id: str, *, cutoff: int | None = None, kind: ReportKind | None = None
    ) -> str:
        params = {"format": "html", "cutoff": cutoff, "kind": kind}
        return self._request("GET", f"/runs/{run_id}/report", params=params).text


def base_url_from_env() -> str:
    return os.environ.get("API_BASE_URL", DEFAULT_BASE_URL)


@cache
def _client_for(base_url: str) -> ApiClient:
    return ApiClient(base_url)


def get_client() -> ApiClient:
    """The client the pages use. Tests monkeypatch this factory."""
    return _client_for(base_url_from_env())
