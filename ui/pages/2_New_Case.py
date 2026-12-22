"""Create a case (inline validation mirroring the API) and upload its documents."""

import datetime as dt

import streamlit as st

from client import JSON, ApiError
from components import (
    api,
    is_valid_ref,
    page_setup,
    remember,
    show_error,
    status_label,
    upload_section,
)

st.set_page_config(page_title="New case", page_icon="🆕", layout="wide")
page_setup("New case")

PATHWAYS = {
    "non_injury_persistent_pain": "Non-injury persistent pain",
    "acute_injury": "Acute injury",
}

client = api()
try:
    versions = client.list_policy_versions()
except ApiError as error:
    show_error(error, "Could not load policy versions")
    versions = []

with st.form("new_case"):
    st.markdown("All fields are required. Use a synthetic reference such as `SYN-0101`.")
    ref = st.text_input(
        "Synthetic patient reference",
        placeholder="SYN-0101",
        help="Starts with SYN-, then 3 to 32 capital letters, digits or hyphens.",
    )
    procedure = st.selectbox("Procedure", ["knee_mri"], format_func=lambda _: "Knee MRI")
    laterality = st.selectbox("Side", ["left", "right", "bilateral"])
    request_date = st.date_input(
        "Request date", value=dt.datetime.now(tz=dt.UTC).date(), format="YYYY-MM-DD"
    )
    pathway = st.selectbox("Policy pathway", list(PATHWAYS), format_func=PATHWAYS.__getitem__)
    by_id = {str(v["id"]): v for v in versions}
    version_id = st.selectbox(
        "Policy version",
        list(by_id),
        format_func=lambda i: (
            f"{by_id[i]['policy_number']} v{by_id[i]['version']} · "
            f"{status_label('policy', by_id[i]['review_status'])}"
        ),
    )
    submitted = st.form_submit_button("Create case")

if submitted:
    problems = []
    if not is_valid_ref(ref.strip()):
        problems.append(
            "The reference must start with `SYN-` followed by 3 to 32 capital letters, "
            "digits or hyphens."
        )
    if not version_id:
        problems.append("Choose a policy version.")
    for problem in problems:
        st.error(f"⛔ {problem}")
    if not problems and version_id:
        try:
            created = client.create_case(
                synthetic_patient_ref=ref.strip(),
                procedure=str(procedure),
                laterality=str(laterality),
                request_date=request_date.isoformat(),
                selected_pathway=str(pathway),
                policy_version_id=version_id,
            )
        except ApiError as error:
            show_error(error, "The case was not created")
        else:
            st.session_state["new_case"] = created
            remember("case_id", str(created["id"]))

case: JSON | None = st.session_state.get("new_case")
if case:
    st.success(f"✅ Case {case['synthetic_patient_ref']} created.")
    st.markdown(status_label("scope", case["scope_status"]))
    if case["scope_status"] != "supported":
        st.warning(
            "⛔ This case is outside the supported scope, so analysis will stop with "
            "`SCOPE_UNSUPPORTED`. Create a new case with a supported procedure and pathway."
        )
    chosen = by_id.get(str(case["policy_version_id"]))
    if chosen and chosen["review_status"] != "confirmed":
        st.warning(
            "📝 The selected policy version is not confirmed, so analysis will stop with "
            "`POLICY_UNCONFIRMED`. Confirm it on the Policy page first."
        )
    st.subheader("Upload documents")
    upload_section(client, str(case["id"]), key="new_case")
    st.page_link(
        "pages/4_Workspace.py",
        label="Continue to the workspace",
        icon="🔎",
        query_params={"case_id": str(case["id"])},
    )
