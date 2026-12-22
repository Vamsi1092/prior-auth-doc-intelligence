"""Run history: every run of a case with its immutable input set, statuses and versions."""

import html

import streamlit as st

from client import ApiError
from components import (
    api,
    fmt_time,
    load_cases,
    page_setup,
    select_case,
    short_id,
    show_error,
    status_label,
)

st.set_page_config(page_title="Run history", page_icon="🕘", layout="wide")
page_setup("Run history")

client = api()
cases = load_cases(client)
case = select_case(cases or [])
if case:
    case_id = str(case["id"])
    try:
        runs = client.list_runs(case_id)
    except ApiError as error:
        show_error(error, "Could not load runs")
        runs = []
    if not runs:
        st.info("No runs yet. Start an analysis in the workspace.")
    else:
        st.dataframe(
            [
                {
                    "Run": short_id(str(r["id"])),
                    "Status": status_label("run", r["status"]),
                    "Review": status_label("review", r["review_status"]),
                    "Stage": (r.get("stage") or "—").replace("_", " "),
                    "Mode": r["execution_mode"],
                    "Error": r.get("error_code") or "",
                    "Created": fmt_time(r["created_at"]),
                    "Started": fmt_time(r.get("started_at")),
                    "Completed": fmt_time(r.get("completed_at")),
                }
                for r in runs
            ],
            hide_index=True,
            width="stretch",
        )
        st.caption("Runs are immutable: new evidence always creates a new run.")
        for r in runs:
            run_id = str(r["id"])
            label = (
                f"{fmt_time(r['created_at'])} · {status_label('run', r['status'])} · "
                f"{status_label('review', r['review_status'])} · {short_id(run_id)}"
            )
            with st.expander(label):
                try:
                    detail = client.get_run(run_id)
                except ApiError as error:
                    show_error(error, "Could not load the run")
                    continue
                st.markdown(
                    f"- **Pipeline version:** `{html.escape(detail['pipeline_version'])}`\n"
                    f"- **Config hash:** `{detail['config_hash'][:16]}`\n"
                    f"- **Policy version:** `{short_id(str(detail['policy_version_id']))}`\n"
                    f"- **Model:** {html.escape(detail.get('model_id') or '— (demo mode)')}\n"
                    f"- **Prompt version:** {html.escape(detail.get('prompt_version') or '—')}"
                )
                if detail.get("error_code"):
                    st.error(
                        f"⛔ `{detail['error_code']}`: "
                        f"{html.escape(detail.get('error_detail') or 'no detail')}"
                    )
                manifest = detail.get("manifest") or []
                st.markdown(f"**Input set ({len(manifest)} documents)**")
                if manifest:
                    st.dataframe(
                        [
                            {
                                "#": d["ordinal"],
                                "Document": d["filename"],
                                "Processing": status_label("processing", d["processing_status"]),
                                "Error": d.get("error_code") or "",
                                "SHA-256": d["sha256"][:16],
                            }
                            for d in manifest
                        ],
                        hide_index=True,
                        width="stretch",
                    )
                c1, c2 = st.columns(2)
                with c1:
                    st.page_link(
                        "pages/4_Workspace.py",
                        label="Open in workspace",
                        icon="🔎",
                        query_params={"case_id": case_id, "run_id": run_id},
                    )
                with c2:
                    st.page_link(
                        "pages/6_Report.py",
                        label="Open report",
                        icon="📄",
                        query_params={"case_id": case_id, "run_id": run_id},
                    )
