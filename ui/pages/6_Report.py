"""Report: choose a stored snapshot (or the live draft), view the HTML, download JSON/HTML."""

from typing import Literal

import streamlit as st

from client import JSON, ApiError
from components import (
    api,
    fmt_time,
    load_cases,
    page_setup,
    select_case,
    select_run,
    show_error,
    status_label,
)

st.set_page_config(page_title="Report", page_icon="📄", layout="wide")
page_setup("Report")

LIVE = "live"

client = api()
cases = load_cases(client)
case = select_case(cases or [])
runs: list[JSON] = []
if case:
    try:
        runs = client.list_runs(str(case["id"]))
    except ApiError as error:
        show_error(error, "Could not load runs")
run = select_run(runs) if case else None
if case and run is None:
    st.info("This case has no runs yet.")

if run:
    run_id = str(run["id"])
    st.markdown(
        f"{status_label('run', run['status'])} · {status_label('review', run['review_status'])}"
    )
    try:
        snapshots = client.list_reports(run_id)
    except ApiError as error:
        show_error(error, "Could not list stored reports")
        snapshots = []

    # One option per (kind, cutoff): JSON and HTML of a snapshot share both.
    options: dict[str, tuple[Literal["original", "reviewed"] | None, int | None, str]] = {
        LIVE: (None, None, "Latest (stored reviewed report, or a live draft)")
    }
    for s in snapshots:
        key = f"{s['kind']}:{s['review_cutoff_seq']}"
        kind: Literal["original", "reviewed"] = (
            "original" if s["kind"] == "original" else "reviewed"
        )
        options.setdefault(
            key,
            (
                kind,
                int(s["review_cutoff_seq"]),
                f"Stored {s['kind']} report · review seq {s['review_cutoff_seq']} · "
                f"{fmt_time(s['created_at'])} · hash {s['content_hash'][:12]}",
            ),
        )
    choice = st.selectbox("Report snapshot", list(options), format_func=lambda k: options[k][2])
    kind_param, cutoff, _ = options[choice or LIVE]

    try:
        report_html = client.get_report_html(run_id, cutoff=cutoff, kind=kind_param)
        report_json = client.get_report_bytes(run_id, fmt="json", cutoff=cutoff, kind=kind_param)
    except ApiError as error:
        show_error(error, "The report is not available")
    else:
        c1, c2 = st.columns(2)
        suffix = f"{run_id[:8]}-{choice.replace(':', '-') if choice else LIVE}"
        c1.download_button(
            "Download JSON",
            data=report_json,
            file_name=f"report-{suffix}.json",
            mime="application/json",
        )
        c2.download_button(
            "Download HTML (print-friendly)",
            data=report_html.encode("utf-8"),
            file_name=f"report-{suffix}.html",
            mime="text/html",
        )
        st.divider()
        st.html(report_html)
