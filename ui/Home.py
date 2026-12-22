"""Streamlit entry point: `uv run streamlit run ui/Home.py --server.address 127.0.0.1`.

The UI talks to the API over HTTP only (see `client.py`); it never imports `priorauth` and
never touches the database. Pages live in `ui/pages/`.
"""

import streamlit as st

from client import ApiError
from components import SAMPLE_LOADER_COMMAND, api, page_setup, show_error

st.set_page_config(page_title="Prior Auth Documentation Review", page_icon="🩺", layout="wide")
page_setup("Prior Authorization Documentation Review")

st.markdown(
    "Check a synthetic knee-MRI prior-authorization packet against a confirmed policy. "
    "Every finding cites the exact evidence; a person reviews before the report is final."
)

client = api()
try:
    health = client.health()
except ApiError as error:
    show_error(error, "API health check failed")
else:
    st.markdown(
        f"**API:** {health.get('api', '?')} · **Database:** {health.get('database', '?')} · "
        f"**Mode:** {health.get('execution_mode', '?')} · **Version:** {health.get('version', '?')}"
    )
st.caption(f"API base URL: `{client.base_url}`")

st.subheader("Workflow")
st.page_link("pages/1_Cases.py", label="1. Cases: open or find a case", icon="📁")
st.page_link(
    "pages/2_New_Case.py", label="2. New case: create a case and upload documents", icon="🆕"
)
st.page_link("pages/3_Policy.py", label="3. Policy: inspect and confirm requirements", icon="📜")
st.page_link(
    "pages/4_Workspace.py", label="4. Workspace: analyse, inspect evidence, review", icon="🔎"
)
st.page_link("pages/5_Run_History.py", label="5. Run history: immutable runs and inputs", icon="🕘")
st.page_link("pages/6_Report.py", label="6. Report: view and download", icon="📄")

with st.expander("No cases yet? Load the synthetic sample cases"):
    st.markdown(
        "The sample loader seeds the fictional policy and five synthetic cases through the "
        "normal intake path. Run it once from the project folder:"
    )
    st.code(SAMPLE_LOADER_COMMAND, language="powershell")
