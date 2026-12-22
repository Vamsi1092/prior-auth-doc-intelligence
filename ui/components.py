"""Shared UI pieces: status badges (icon + text, never color alone), the synthetic-data banner,
the evidence view with the quote highlighted in its segment, error display and selectors.

Pure helpers (`status_label`, `highlight_segment`, `is_valid_ref`, ...) hold the logic so they
can be unit-tested without Streamlit.
"""

from __future__ import annotations

import html
import re
import uuid
from collections.abc import Iterable
from typing import Any

import streamlit as st

import client
from client import JSON, ApiClient, ApiError, UploadFile

SYN_REF_PATTERN = re.compile(r"^SYN-[A-Z0-9-]{3,32}$")  # mirrors the API's CaseCreate

# (icon, text) per status kind. Every badge shows text; the icon is a second cue, not the only one.
_BADGES: dict[str, dict[str, tuple[str, str]]] = {
    "finding": {
        "supported": ("✅", "Supported"),
        "insufficient": ("⚠️", "Insufficient"),
        "not_found": ("🔍", "Not found"),
        "conflicting": ("⚡", "Conflicting"),
        "needs_review": ("❓", "Needs review"),
        "not_applicable": ("⊘", "Not applicable"),
    },
    "run": {
        "queued": ("⏳", "Queued"),
        "running": ("🔄", "Running"),
        "awaiting_review": ("✋", "Awaiting review"),
        "finalizing": ("📝", "Finalizing"),
        "completed": ("✔️", "Completed"),
        "failed": ("⛔", "Failed"),
        "cancelled": ("🚫", "Cancelled"),
    },
    "review": {
        "unreviewed": ("○", "Unreviewed"),
        "in_progress": ("✎", "Review in progress"),
        "reviewed_with_open_items": ("📌", "Reviewed with open items"),
        "reviewed": ("☑️", "Reviewed"),
    },
    "processing": {
        "pending": ("⏳", "Pending"),
        "processed": ("✅", "Processed"),
        "failed": ("⛔", "Failed"),
    },
    "policy": {
        "proposed": ("📝", "Proposed (not confirmed)"),
        "confirmed": ("✅", "Confirmed"),
        "rejected": ("🚫", "Rejected"),
    },
    "scope": {
        "supported": ("✅", "Scope supported"),
        "unsupported": ("⛔", "Scope unsupported"),
    },
    "marker": {
        "not_reviewed": ("○", "Not reviewed"),
        "confirmed": ("👍", "Confirmed by reviewer"),
        "overridden": ("✏️", "Overridden by reviewer"),
        "follow_up": ("📌", "Follow-up recorded"),
    },
    "upload": {
        "accepted": ("✅", "Accepted"),
        "duplicate": ("♻️", "Already uploaded"),
        "rejected": ("⛔", "Rejected"),
    },
}

FINDING_STATUSES = tuple(_BADGES["finding"])
SAMPLE_LOADER_COMMAND = "uv run python scripts/seed.py"


# ------------------------------------------------------------------ pure helpers


def status_label(kind: str, value: str | None) -> str:
    """Icon plus readable text for a status; unknown values still show their raw text."""
    if value is None:
        return "— None"
    icon, text = _BADGES.get(kind, {}).get(value, ("•", value.replace("_", " ").capitalize()))
    return f"{icon} {text}"


def is_valid_ref(ref: str) -> bool:
    return bool(SYN_REF_PATTERN.fullmatch(ref))


def _locate(text: str, quote: str, start: int | None, end: int | None) -> tuple[int, int] | None:
    if start is not None and end is not None and 0 <= start < end <= len(text):
        return start, end
    if quote:
        found = text.find(quote)
        if found >= 0:
            return found, found + len(quote)
    return None


def highlight_segment(text: str, quote: str, start: int | None, end: int | None) -> str:
    """Segment text as escaped HTML with the cited span wrapped in <mark>.

    Offsets are relative to the segment's canonical text (computed by the API's validator).
    If they are missing or out of range, the quote is searched for; if still not found the
    text is shown without a highlight. Everything is HTML-escaped.
    """
    span = _locate(text, quote, start, end)
    if span is None:
        return f'<div class="segment">{html.escape(text)}</div>'
    a, b = span
    return (
        '<div class="segment" style="white-space: pre-wrap">'
        f"{html.escape(text[:a])}"
        f'<mark aria-label="cited quote"><strong>{html.escape(text[a:b])}</strong></mark>'
        f"{html.escape(text[b:])}</div>"
    )


def count_by_status(statuses: Iterable[str]) -> dict[str, int]:
    counts = dict.fromkeys(FINDING_STATUSES, 0)
    for status in statuses:
        counts[status] = counts.get(status, 0) + 1
    return counts


def is_leaf(finding: JSON) -> bool:
    """Leaf requirements carry `calculation_details.kind == "leaf"`; groups and gates
    summarize their leaves, so counting them too would count one gap several times."""
    details = finding.get("calculation_details") or finding.get("calculation") or {}
    return isinstance(details, dict) and details.get("kind") == "leaf"


def short_id(value: str | None) -> str:
    return value[:8] if value else "—"


def fmt_time(value: str | None) -> str:
    return value.replace("T", " ")[:19] if value else "—"


def new_key(prefix: str) -> str:
    return f"ui-{prefix}-{uuid.uuid4().hex}"


# ------------------------------------------------------------------ Streamlit pieces


def api() -> ApiClient:
    return client.get_client()


def page_setup(title: str) -> None:
    """Title plus the synthetic-data banner; every page calls this first."""
    st.title(title)
    synthetic_banner()


def synthetic_banner() -> None:
    st.warning(
        "**Synthetic data only.** This demo uses fictional patients and a fictional policy. "
        "Never enter real patient information. Findings describe what the documents record; "
        "they are not an approval prediction.",
        icon="🧪",
    )


def show_error(error: ApiError, context: str = "") -> None:
    prefix = f"{context}: " if context else ""
    st.error(f"⛔ {prefix}{error.message} (code `{error.code}`, HTTP {error.status})")


def badge(kind: str, value: str | None) -> None:
    st.markdown(f"**{status_label(kind, value)}**")


def query_param(name: str) -> str | None:
    value = st.query_params.get(name)
    return value or st.session_state.get(name)


def remember(name: str, value: str | None) -> None:
    if value:
        st.session_state[name] = value
        st.query_params[name] = value


def select_case(cases: list[JSON], label: str = "Case") -> JSON | None:
    """Selectbox of cases, preselecting the case from the URL or session."""
    if not cases:
        st.info(f"No cases yet. Create one on the New Case page or run `{SAMPLE_LOADER_COMMAND}`.")
        return None
    ids = [str(c["id"]) for c in cases]
    wanted = query_param("case_id")
    index = ids.index(wanted) if wanted in ids else 0
    by_id = {str(c["id"]): c for c in cases}
    chosen = st.selectbox(
        label,
        ids,
        index=index,
        format_func=lambda i: f"{by_id[i]['synthetic_patient_ref']} ({short_id(i)})",
    )
    remember("case_id", chosen)
    return by_id.get(chosen) if chosen else None


def select_run(runs: list[JSON], label: str = "Run") -> JSON | None:
    if not runs:
        return None
    ids = [str(r["id"]) for r in runs]
    wanted = query_param("run_id")
    index = ids.index(wanted) if wanted in ids else 0
    by_id = {str(r["id"]): r for r in runs}
    chosen = st.selectbox(
        label,
        ids,
        index=index,
        format_func=lambda i: (
            f"{fmt_time(by_id[i]['created_at'])} · {status_label('run', by_id[i]['status'])}"
            f" · {short_id(i)}"
        ),
    )
    remember("run_id", chosen)
    return by_id.get(chosen) if chosen else None


def load_cases(client_: ApiClient) -> list[JSON] | None:
    try:
        items: list[JSON] = client_.list_cases(limit=100)["items"]
    except ApiError as error:
        show_error(error, "Could not load cases")
        return None
    return items


def segments_for(client_: ApiClient, document_id: str) -> list[JSON]:
    """Segments are immutable, so cache them per session."""
    cache: dict[str, list[JSON]] = st.session_state.setdefault("_segments", {})
    if document_id not in cache:
        cache[document_id] = client_.get_segments(document_id)["segments"]
    return cache[document_id]


def evidence_view(client_: ApiClient, evidence: list[JSON]) -> None:
    """Each evidence link: document, page, relationship and the quote highlighted in context."""
    if not evidence:
        st.caption("No evidence linked to this finding.")
        return
    for item in evidence:
        page = item.get("page_number")
        where = f"{item.get('filename') or 'unknown document'}, page {page if page else '—'}"
        st.markdown(
            f"**{item.get('relationship', 'evidence').capitalize()}** · {html.escape(where)}"
            + (f" · fact `{item['ref']}`" if item.get("ref") else "")
        )
        quote = str(item.get("quote", ""))
        segment_text: str | None = None
        if item.get("document_id") and item.get("segment_id"):
            try:
                segments = segments_for(client_, str(item["document_id"]))
                segment_text = next(
                    (s["text"] for s in segments if s["id"] == item["segment_id"]), None
                )
            except ApiError as error:
                show_error(error, "Could not load the source segment")
        if segment_text is None:
            st.markdown(f"> {html.escape(quote)}")
            continue
        st.markdown(
            highlight_segment(segment_text, quote, item.get("char_start"), item.get("char_end")),
            unsafe_allow_html=True,
        )


def upload_section(client_: ApiClient, case_id: str, key: str) -> None:
    """Upload PDF/TXT files to a case and show each file's outcome."""
    files = st.file_uploader(
        "Upload PDF or TXT documents",
        type=["pdf", "txt"],
        accept_multiple_files=True,
        key=f"uploader_{key}",
        help="Synthetic documents only. Each file's processing result is shown below.",
    )
    if st.button("Upload selected files", key=f"upload_{key}", disabled=not files):
        payload = [
            UploadFile(f.name, f.getvalue(), f.type or "application/octet-stream")
            for f in files or []
        ]
        try:
            result = client_.upload_documents(case_id, payload)
        except ApiError as error:
            show_error(error, "Upload failed")
            return
        st.session_state[f"upload_result_{key}"] = result["outcomes"]
    outcomes: list[JSON] | None = st.session_state.get(f"upload_result_{key}")
    if outcomes:
        st.markdown("**Upload results**")
        for outcome in outcomes:
            parts = [
                status_label("upload", outcome.get("outcome")),
                f"`{outcome['filename']}`",
            ]
            if outcome.get("processing_status"):
                parts.append(status_label("processing", outcome["processing_status"]))
            if outcome.get("segment_count"):
                parts.append(f"{outcome['segment_count']} segments")
            if outcome.get("error_code"):
                parts.append(f"error `{outcome['error_code']}`")
            if outcome.get("message"):
                parts.append(html.escape(str(outcome["message"])))
            st.markdown("- " + " · ".join(parts))


def documents_table(documents: list[JSON]) -> None:
    if not documents:
        st.caption("No documents uploaded yet.")
        return
    rows: list[dict[str, Any]] = [
        {
            "Document": d["original_filename"],
            "Processing": status_label("processing", d["processing_status"]),
            "Pages": str(d.get("page_count") or "—"),
            "Error": d.get("error_code") or "",
            "Detail": d.get("error_detail") or "",
            "Uploaded": fmt_time(d.get("created_at")),
        }
        for d in documents
    ]
    st.dataframe(rows, hide_index=True, width="stretch")
