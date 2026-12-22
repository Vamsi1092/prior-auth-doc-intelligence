"""AppTest smoke tests: every page renders against the fake API without exceptions, shows the
synthetic-data banner, and shows statuses as icon plus text."""

import pytest
from streamlit.testing.v1 import AppTest

from tests.ui.conftest import APP, CASE_ID, RUN_ID, FakeApi

PAGES = [
    "pages/1_Cases.py",
    "pages/2_New_Case.py",
    "pages/3_Policy.py",
    "pages/4_Workspace.py",
    "pages/5_Run_History.py",
    "pages/6_Report.py",
]


def _texts(at: AppTest) -> str:
    parts = [m.value for m in at.markdown]
    parts += [str(e.label) for e in at.expander]
    parts += [str(m.label) for m in at.metric]
    parts += [w.body for w in at.warning] + [i.body for i in at.info] + [s.body for s in at.success]
    return "\n".join(str(p) for p in parts)


def _open(page: str | None = None, **params: str) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    if page:
        at.switch_page(page)
        for name, value in params.items():
            at.query_params[name] = value
        at.run()
    return at


def _assert_clean(at: AppTest) -> None:
    assert not at.exception, [e.value for e in at.exception]
    assert any("Synthetic data only" in w.body for w in at.warning)


def test_home_renders_with_health(fake_api: FakeApi) -> None:
    at = _open()
    _assert_clean(at)
    assert "Database:** ok" in _texts(at)


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders(fake_api: FakeApi, page: str) -> None:
    at = _open(page, case_id=CASE_ID, run_id=RUN_ID)
    _assert_clean(at)
    assert not at.error, [e.value for e in at.error]


def test_cases_page_shows_counts_and_status_text(fake_api: FakeApi) -> None:
    at = _open("pages/1_Cases.py")
    _assert_clean(at)
    table = at.dataframe[0].value
    assert table["Case ref"].tolist() == ["SYN-0001"]
    assert table["Documents"].tolist() == [1]
    assert "Awaiting review" in table["Latest run"].iloc[0]


def test_workspace_shows_checklist_evidence_and_counts(fake_api: FakeApi) -> None:
    at = _open("pages/4_Workspace.py", case_id=CASE_ID, run_id=RUN_ID)
    _assert_clean(at)
    text = _texts(at)
    # Status as icon + text, in policy order, groups flagged.
    labels = [str(e.label) for e in at.expander]
    keys = [label.split(" · ")[-1] for label in labels if " · " in label]
    assert keys == ["NI (group)", "NI.1", "NI.2"]
    assert "✅ Supported" in text
    assert "🔍 Not found" in text
    # Headline counts count leaves only, never a percentage.
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["✅ Supported"] == "1"
    assert metrics["🔍 Not found"] == "1"
    assert "%" not in "".join(metrics.values())
    # Evidence: quote highlighted inside the escaped segment, with document and page.
    assert "<mark" in text
    assert "&lt;despite&gt;" in text
    assert "01_progress_note.txt, page 1" in text
    # Review forms for the two leaves, plus finish/cancel controls.
    assert len([b for b in at.button if b.label == "Save review action"]) == 2
    assert any(b.label == "Finish review and create the report" for b in at.button)


def test_override_without_reason_is_blocked_client_side(fake_api: FakeApi) -> None:
    at = _open("pages/4_Workspace.py", case_id=CASE_ID, run_id=RUN_ID)
    radio = next(
        r for r in at.radio if r.key and r.key.endswith("66666666-6666-6666-6666-666666666662")
    )
    radio.set_value("override")
    submit = [b for b in at.button if b.label == "Save review action"][1]
    submit.click()
    at.run()
    assert any("needs a reason" in e.value for e in at.error)
    assert not [
        r for r in fake_api.requests if r.url.path.endswith("/reviews") and r.method == "POST"
    ]


def test_confirm_sends_review_with_event_key(fake_api: FakeApi) -> None:
    at = _open("pages/4_Workspace.py", case_id=CASE_ID, run_id=RUN_ID)
    submit = next(b for b in at.button if b.label == "Save review action")
    submit.click()
    at.run()
    posts = [r for r in fake_api.requests if r.method == "POST" and "/findings/" in r.url.path]
    assert len(posts) == 1
    assert b'"event_key":"ui-review-' in posts[0].content.replace(b" ", b"")


def test_new_case_rejects_invalid_ref(fake_api: FakeApi) -> None:
    at = _open("pages/2_New_Case.py")
    at.text_input[0].input("PAT-1")
    at.button[0].click()
    at.run()
    assert any("must start with `SYN-`" in e.value for e in at.error)
    assert not [r for r in fake_api.requests if r.method == "POST"]


def test_policy_page_shows_tree_and_confirmation_form(fake_api: FakeApi) -> None:
    at = _open("pages/3_Policy.py")
    _assert_clean(at)
    assert "NI.1" in _texts(at)
    at.selectbox[0].set_value("11111111-1111-1111-1111-222222222222")
    at.run()
    assert any(b.label == "Submit decision" for b in at.button)
    assert "Proposed (not confirmed)" in _texts(at)


def test_report_page_offers_downloads(fake_api: FakeApi) -> None:
    at = _open("pages/6_Report.py", case_id=CASE_ID, run_id=RUN_ID)
    _assert_clean(at)
    options = at.selectbox[2].options
    assert len(options) == 2  # live + one stored snapshot (json/html deduplicated)
    downloads = [r for r in fake_api.requests if r.url.path.endswith("/report")]
    assert {r.url.params.get("format") for r in downloads} == {"html", "json"}
