"""Case list: search by synthetic ref, filter by run/review state, counts, latest run."""

from typing import Any

import streamlit as st

from client import JSON, ApiError
from components import (
    SAMPLE_LOADER_COMMAND,
    api,
    fmt_time,
    load_cases,
    page_setup,
    show_error,
    status_label,
)

st.set_page_config(page_title="Cases", page_icon="📁", layout="wide")
page_setup("Cases")

client = api()
cases = load_cases(client)

with st.expander("Load the synthetic sample cases"):
    st.markdown("Seeds the fictional policy and the synthetic sample cases (safe to repeat):")
    st.code(SAMPLE_LOADER_COMMAND, language="powershell")

if cases is not None:
    if not cases:
        st.info("No cases yet. Create one on the New Case page or load the sample cases.")
        st.page_link("pages/2_New_Case.py", label="Create a case", icon="🆕")
    else:
        rows: list[dict[str, Any]] = []
        for case in cases:
            case_id = str(case["id"])
            counts: JSON = {}
            latest: JSON | None = None
            try:
                counts = client.get_case(case_id).get("document_counts", {})
                runs = client.list_runs(case_id)
                latest = runs[0] if runs else None
            except ApiError as error:
                show_error(error, f"Could not load details for {case['synthetic_patient_ref']}")
            rows.append(
                {
                    "case": case,
                    "Case ref": case["synthetic_patient_ref"],
                    "Side": case["laterality"],
                    "Request date": case["request_date"],
                    "Pathway": case["selected_pathway"].replace("_", " "),
                    "Scope": status_label("scope", case["scope_status"]),
                    "Documents": counts.get("total", 0),
                    "Processed": counts.get("processed", 0),
                    "Failed": counts.get("failed", 0),
                    "Latest run": status_label("run", latest["status"]) if latest else "No run",
                    "Review": status_label("review", latest["review_status"]) if latest else "—",
                    "Last run at": fmt_time(latest["created_at"]) if latest else "—",
                    "_run_status": latest["status"] if latest else "none",
                    "_review_status": latest["review_status"] if latest else "none",
                }
            )

        col1, col2, col3 = st.columns(3)
        search = col1.text_input("Search by synthetic case ref", placeholder="SYN-0001")
        run_states = sorted({r["_run_status"] for r in rows})
        review_states = sorted({r["_review_status"] for r in rows})
        run_filter = col2.multiselect(
            "Latest run status", run_states, format_func=lambda v: status_label("run", v)
        )
        review_filter = col3.multiselect(
            "Review status", review_states, format_func=lambda v: status_label("review", v)
        )
        shown = [
            r
            for r in rows
            if search.strip().upper() in r["Case ref"].upper()
            and (not run_filter or r["_run_status"] in run_filter)
            and (not review_filter or r["_review_status"] in review_filter)
        ]
        st.caption(f"{len(shown)} of {len(rows)} cases")
        st.dataframe(
            [{k: v for k, v in r.items() if k != "case" and not k.startswith("_")} for r in shown],
            hide_index=True,
            width="stretch",
        )
        st.subheader("Open a case")
        for r in shown:
            case_id = str(r["case"]["id"])
            c1, c2 = st.columns(2)
            with c1:
                st.page_link(
                    "pages/4_Workspace.py",
                    label=f"Workspace: {r['Case ref']}",
                    icon="🔎",
                    query_params={"case_id": case_id},
                )
            with c2:
                st.page_link(
                    "pages/5_Run_History.py",
                    label=f"Run history: {r['Case ref']}",
                    icon="🕘",
                    query_params={"case_id": case_id},
                )
