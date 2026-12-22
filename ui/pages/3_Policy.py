"""Policy inspector: versions, source, requirement tree, confirmation record; confirm a version."""

import html
import json
from typing import Any

import streamlit as st

from client import JSON, ApiError
from components import api, fmt_time, page_setup, show_error, status_label

st.set_page_config(page_title="Policy", page_icon="📜", layout="wide")
page_setup("Policy inspector")

NODE_LABELS = {
    "all": "ALL of",
    "any": "ANY of",
    "applicability": "Applies when",
    "predicate": "Requirement",
}


def _compact(value: Any) -> str:
    return html.escape(json.dumps(value, sort_keys=True, default=str))


def tree_lines(node: JSON, depth: int = 0) -> list[str]:
    indent = "  " * depth
    label = NODE_LABELS.get(str(node["node_type"]), str(node["node_type"]))
    line = (
        f"{indent}- **{html.escape(str(node['key']))}** · {label}: "
        f"{html.escape(str(node['description']))}"
    )
    lines = [line]
    if node.get("source_locator"):
        lines.append(f"{indent}  - Source: `{_compact(node['source_locator'])}`")
    if node.get("clarification_question"):
        lines.append(f"{indent}  - Question: _{html.escape(str(node['clarification_question']))}_")
    for child in node.get("children", []):
        lines.extend(tree_lines(child, depth + 1))
    return lines


client = api()
try:
    versions = client.list_policy_versions()
except ApiError as error:
    show_error(error, "Could not load policy versions")
    versions = []

if not versions:
    st.info("No policy versions yet. Run `uv run python scripts/seed.py` to load the demo policy.")
else:
    st.subheader("Version history")
    st.dataframe(
        [
            {
                "Policy": v["policy_number"],
                "Version": v["version"],
                "Title": v["title"],
                "Mode": v["mode"].replace("_", " "),
                "Status": status_label("policy", v["review_status"]),
                "Effective": v.get("effective_date") or "—",
                "Config hash": v["config_hash"][:12],
            }
            for v in versions
        ],
        hide_index=True,
        width="stretch",
    )
    by_id = {str(v["id"]): v for v in versions}
    version_id = st.selectbox(
        "Inspect version",
        list(by_id),
        format_func=lambda i: (
            f"{by_id[i]['policy_number']} v{by_id[i]['version']} · "
            f"{status_label('policy', by_id[i]['review_status'])}"
        ),
    )
    detail: JSON | None = None
    if version_id:
        try:
            detail = client.get_policy_version(version_id)
        except ApiError as error:
            show_error(error, "Could not load the policy version")

    if detail:
        st.subheader(f"{detail['title']} (v{detail['version']})")
        st.markdown(f"**{status_label('policy', detail['review_status'])}**")
        if detail["mode"] == "fictional_demo":
            st.info("🧪 Fictional demo policy: it does not represent any real payer's rules.")
        c1, c2 = st.columns(2)
        c1.markdown(
            f"- **Payer:** {html.escape(detail['payer'])}\n"
            f"- **Policy number:** {html.escape(detail['policy_number'])}\n"
            f"- **Mode:** {detail['mode'].replace('_', ' ')}\n"
            f"- **Effective date:** {detail.get('effective_date') or '—'}"
        )
        c2.markdown(
            f"- **Source:** {html.escape(detail.get('source_url') or '—')}\n"
            f"- **Retrieved:** {fmt_time(detail.get('retrieved_at'))}\n"
            f"- **Source hash:** `{detail['source_hash'][:16]}`\n"
            f"- **Config hash:** `{detail['config_hash'][:16]}`"
        )
        st.markdown(
            f"**Confirmation record:** reviewer `{html.escape(detail.get('reviewer_ref') or '—')}`"
            f" at {fmt_time(detail.get('reviewed_at'))}"
        )
        if detail.get("scope"):
            st.markdown(f"**Scope:** `{_compact(detail['scope'])}`")

        st.subheader("Requirement tree")
        st.markdown("\n".join(tree_lines(detail["requirements"])))

        if detail["review_status"] == "proposed":
            st.subheader("Review this proposed version")
            st.markdown(
                "A proposed version cannot be used for analysis until a maintainer confirms "
                "it. Confirmed versions are immutable; changes need a new version."
            )
            with st.form("policy_review"):
                reviewer = st.text_input("Reviewer reference", value="reviewer:demo")
                decision = st.radio(
                    "Decision",
                    ["confirm", "reject"],
                    format_func=lambda d: "Confirm" if d == "confirm" else "Reject",
                )
                checked = st.checkbox("I have checked every requirement against the source.")
                submitted = st.form_submit_button("Submit decision")
            if submitted:
                if not reviewer.strip():
                    st.error("⛔ Enter a reviewer reference.")
                elif not checked:
                    st.error("⛔ Tick the confirmation box to record a decision.")
                else:
                    try:
                        result = client.review_policy_version(
                            str(detail["id"]),
                            decision="reject" if decision == "reject" else "confirm",
                            reviewer_ref=reviewer.strip(),
                        )
                    except ApiError as error:
                        show_error(error, "The decision was not recorded")
                    else:
                        st.success(
                            f"Recorded: {status_label('policy', result['review_status'])}. "
                            "Reload the page to see the updated history."
                        )
