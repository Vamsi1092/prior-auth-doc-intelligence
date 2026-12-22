"""Case workspace: context, documents, analysis control, checklist, evidence and review."""

import html
from typing import Literal

import streamlit as st

from client import JSON, ApiClient, ApiError
from components import (
    FINDING_STATUSES,
    api,
    count_by_status,
    documents_table,
    evidence_view,
    fmt_time,
    is_leaf,
    load_cases,
    new_key,
    page_setup,
    remember,
    select_case,
    select_run,
    show_error,
    status_label,
    upload_section,
)

st.set_page_config(page_title="Workspace", page_icon="🔎", layout="wide")
page_setup("Case workspace")

ACTIVE = {"queued", "running", "finalizing"}
ACTION_LABELS = {
    "confirm": "Confirm the machine finding",
    "override": "Override the status (reason required)",
    "follow_up": "Record an unresolved follow-up",
}

client = api()

flash = st.session_state.pop("flash", None)
if flash:
    st.success(flash)


def context_summary(detail: JSON) -> None:
    policy = detail.get("policy_version") or {}
    counts = detail.get("document_counts") or {}
    c1, c2, c3 = st.columns(3)
    c1.markdown(
        f"**{html.escape(detail['synthetic_patient_ref'])}**  \n"
        f"Knee MRI · {detail['laterality']} · requested {detail['request_date']}"
    )
    c2.markdown(
        f"**Pathway:** {detail['selected_pathway'].replace('_', ' ')}  \n"
        f"{status_label('scope', detail['scope_status'])}"
    )
    c3.markdown(
        f"**Policy:** {html.escape(str(policy.get('policy_number', '?')))} "
        f"v{policy.get('version', '?')}  \n"
        f"{status_label('policy', policy.get('review_status'))}  \n"
        f"Documents: {counts.get('total', 0)} total, {counts.get('processed', 0)} processed, "
        f"{counts.get('failed', 0)} failed"
    )
    if detail["scope_status"] != "supported":
        st.warning("⛔ Unsupported scope: analysis will stop with `SCOPE_UNSUPPORTED`.")
    if policy.get("review_status") != "confirmed":
        st.warning(
            "📝 The policy version is not confirmed: analysis will stop with "
            "`POLICY_UNCONFIRMED`. Confirm it on the Policy page."
        )


def start_analysis(case_id: str) -> None:
    key_name = f"start_key_{case_id}"
    key = st.session_state.setdefault(key_name, new_key("run"))
    try:
        created = client.start_run(case_id, idempotency_key=key)
    except ApiError as error:
        show_error(error, "Analysis was not started")
        return
    st.session_state.pop(key_name, None)
    remember("run_id", str(created["run_id"]))
    st.session_state["flash"] = (
        f"Analysis queued ({status_label('run', created['status'])}). "
        "The worker picks it up; press Refresh to follow its progress."
    )
    st.rerun()


def run_header(run: JSON) -> None:
    c1, c2, c3 = st.columns(3)
    c1.markdown(f"**Run:** {status_label('run', run['status'])}")
    c2.markdown(f"**Review:** {status_label('review', run['review_status'])}")
    c3.markdown(f"**Stage:** {(run.get('stage') or '—').replace('_', ' ')}")
    st.caption(
        f"Mode {run['execution_mode']} · created {fmt_time(run['created_at'])} · "
        f"started {fmt_time(run.get('started_at'))} · completed {fmt_time(run.get('completed_at'))}"
    )
    if run.get("error_code"):
        st.error(
            f"⛔ Error `{run['error_code']}`"
            + (f": {html.escape(run['error_detail'])}" if run.get("error_detail") else "")
        )
    if run["status"] in ACTIVE:
        st.info("🔄 Processing. Press **Refresh status** to update; the page does not auto-poll.")
    stages = run.get("stages") or []
    if stages:
        with st.expander(f"Processing stages ({len(stages)} events)"):
            st.dataframe(
                [
                    {
                        "Time": fmt_time(e["created_at"]),
                        "Stage": (e.get("stage") or "—").replace("_", " "),
                        "Event": e["event_type"].replace("_", " "),
                    }
                    for e in stages
                ],
                hide_index=True,
                width="stretch",
            )


def headline_counts(findings: list[JSON], effective: dict[str, JSON]) -> None:
    leaves = [f for f in findings if is_leaf(f)] or findings
    statuses = [
        str(effective.get(str(f["id"]), {}).get("effective_status", f["status"])) for f in leaves
    ]
    counts = count_by_status(statuses)
    st.markdown(f"**Requirement findings ({len(leaves)}), by reviewed status**")
    columns = st.columns(len(counts))
    for column, (status, count) in zip(columns, counts.items(), strict=True):
        column.metric(status_label("finding", status), count)
    st.caption(
        "Documentation counts only: this is not an approval likelihood or a readiness score."
    )


def review_form(run_id: str, finding: JSON, reviewer: str) -> None:
    fid = str(finding["id"])
    with st.form(f"review_{fid}"):
        action = st.radio(
            "Review action",
            list(ACTION_LABELS),
            format_func=ACTION_LABELS.__getitem__,
            key=f"action_{fid}",
        )
        new_status = st.selectbox(
            "New status (override only)",
            FINDING_STATUSES,
            format_func=lambda s: status_label("finding", s),
            key=f"new_status_{fid}",
        )
        reason = st.text_area(
            "Reason (required for an override)", max_chars=2000, key=f"reason_{fid}"
        )
        submitted = st.form_submit_button("Save review action")
    if not submitted:
        return
    if not reviewer.strip():
        st.error("⛔ Enter a reviewer reference above.")
        return
    if action == "override" and not reason.strip():
        st.error("⛔ An override needs a reason.")
        return
    key_name = f"event_key_{fid}"
    event_key = st.session_state.setdefault(key_name, new_key("review"))
    chosen: Literal["confirm", "override", "follow_up"] = (
        "override" if action == "override" else "follow_up" if action == "follow_up" else "confirm"
    )
    try:
        saved = client.create_review(
            fid,
            reviewer_ref=reviewer.strip(),
            action=chosen,
            event_key=event_key,
            new_status=str(new_status) if chosen == "override" else None,
            reason=reason.strip() or None,
        )
    except ApiError as error:
        show_error(error, "The review action was not saved")
        return
    st.session_state.pop(key_name, None)
    st.session_state["flash"] = (
        f"Saved {saved['action'].replace('_', ' ')} on {finding['requirement_key']} "
        f"(seq {saved['seq']})."
    )
    st.rerun()


def finding_panel(
    c: ApiClient,
    run: JSON,
    finding: JSON,
    effective: JSON | None,
    actions: list[JSON],
    reviewer: str,
) -> None:
    original = str(finding["status"])
    current = str(effective["effective_status"]) if effective else original
    leaf = is_leaf(finding)
    title = f"{status_label('finding', current)} · {finding['requirement_key']}"
    if not leaf:
        title += " (group)"
    with st.expander(title):
        st.markdown(html.escape(str(finding["explanation"])))
        st.markdown(
            f"Original: **{status_label('finding', original)}** · "
            f"Reviewed: **{status_label('finding', current)}** · "
            f"{status_label('marker', effective['review_marker'] if effective else 'not_reviewed')}"
            + (" · 📌 open item" if effective and effective.get("open_item") else "")
        )
        if finding.get("clarification_question"):
            st.markdown(
                f"**Documentation question:** _{html.escape(finding['clarification_question'])}_"
            )
        if finding.get("calculation_details"):
            st.markdown("**Calculation details**")
            st.json(finding["calculation_details"], expanded=False)
        st.markdown("**Evidence**")
        evidence_view(c, finding.get("evidence") or [])
        mine = [a for a in actions if str(a["finding_id"]) == str(finding["id"])]
        if mine:
            st.markdown("**Review history** (append-only)")
            for a in mine:
                change = (
                    f" → {status_label('finding', a['new_status'])}" if a.get("new_status") else ""
                )
                why = f": {html.escape(a['reason'])}" if a.get("reason") else ""
                who = html.escape(a["reviewer_ref"])
                st.markdown(
                    f"- seq {a['seq']} · {fmt_time(a['created_at'])} · `{who}`"
                    f" · {a['action'].replace('_', ' ')}{change}{why}"
                )
        if run["status"] == "awaiting_review" and leaf:
            review_form(str(run["id"]), finding, reviewer)


def finish_review(run: JSON, open_items: list[str], reviewer: str) -> None:
    run_id = str(run["id"])
    st.subheader("Finish review")
    if open_items:
        st.markdown(
            f"📌 {len(open_items)} open item(s): {', '.join(open_items)}. Finalizing now gives "
            "**reviewed with open items**, with them listed in the report."
        )
    else:
        st.markdown("No open items: finalizing gives **reviewed**.")
    c1, c2 = st.columns(2)
    with c1:
        if st.button("Finish review and create the report", type="primary"):
            resume(run_id, "finalize", reviewer)
    with c2:
        sure = st.checkbox("I want to cancel this run (no reviewed report)")
        if st.button("Cancel run", disabled=not sure):
            resume(run_id, "cancel", reviewer)


def resume(run_id: str, intent: Literal["finalize", "cancel"], reviewer: str) -> None:
    # Kept after success on purpose: a repeated click reuses the key and never duplicates.
    key = st.session_state.setdefault(f"resume_{intent}_{run_id}", new_key(intent))
    try:
        accepted = client.resume_run(
            run_id, intent=intent, idempotency_key=key, requested_by=reviewer.strip() or None
        )
    except ApiError as error:
        show_error(error, f"Could not {intent} the run")
        return
    st.session_state["flash"] = (
        f"{intent.capitalize()} queued at review seq {accepted['cutoff_seq']}. "
        "The worker processes it; press Refresh status."
    )
    st.rerun()


cases = load_cases(client)
case = select_case(cases or [])
if case:
    case_id = str(case["id"])
    try:
        detail = client.get_case(case_id)
        documents = client.list_documents(case_id)
        runs = client.list_runs(case_id)
    except ApiError as error:
        show_error(error, "Could not load the case")
        st.stop()

    context_summary(detail)

    st.subheader("Documents")
    documents_table(documents)
    with st.expander("Add documents"):
        st.caption("New evidence needs a new analysis run; earlier runs stay unchanged.")
        upload_section(client, case_id, key=f"ws_{case_id}")

    st.subheader("Analysis")
    b1, b2 = st.columns(2)
    with b1:
        if st.button("Start new analysis", type="primary", disabled=not documents):
            start_analysis(case_id)
    with b2:
        st.button("Refresh status")  # any click reruns the page and refetches

    run_summary = select_run(runs, "Run")
    if run_summary is None:
        st.info("No analysis run yet for this case.")
        st.stop()
    run_id = str(run_summary["id"])
    try:
        run = client.get_run(run_id)
        review = client.list_reviews(run_id) if run.get("findings") else None
    except ApiError as error:
        show_error(error, "Could not load the run")
        st.stop()

    run_header(run)
    findings: list[JSON] = run.get("findings") or []
    if findings:
        effective = {str(f["finding_id"]): f for f in (review or {}).get("findings", [])}
        actions: list[JSON] = (review or {}).get("actions", [])
        open_items: list[str] = (review or {}).get("open_items", [])
        headline_counts(findings, effective)

        reviewer = ""
        if run["status"] == "awaiting_review":
            reviewer = st.text_input(
                "Reviewer reference", value=st.session_state.get("reviewer", "reviewer:demo")
            )
            st.session_state["reviewer"] = reviewer

        st.subheader("Checklist (policy order)")
        for finding in findings:
            finding_panel(
                client, run, finding, effective.get(str(finding["id"])), actions, reviewer
            )

        if run["status"] == "awaiting_review":
            finish_review(run, open_items, reviewer)
    if run["status"] == "completed":
        st.page_link(
            "pages/6_Report.py",
            label="Open the report",
            icon="📄",
            query_params={"case_id": case_id, "run_id": run_id},
        )
