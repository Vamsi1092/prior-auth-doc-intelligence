"""M6 demonstrable outcome: run, override with a reason, finalize, add a document, re-run.

    docker compose up -d db
    uv run alembic upgrade head
    uv run python scripts/seed.py
    uv run python scripts/review_scenario.py

Everything runs in this process, as in `scripts/demo_runs.py`: the FastAPI app through its
HTTP interface (TestClient) and one worker with the real LangGraph graph and Postgres
checkpointer, in demo mode. Each invocation creates a fresh synthetic case (SYN-M6-xxxxxx)
from the sample packet of case_002, so it can be repeated; nothing existing is changed.
"""

import hashlib
import uuid
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from priorauth.api.main import create_app
from priorauth.config import get_settings
from priorauth.db.session import get_sessionmaker
from priorauth.worker.main import Worker, checkpointer, make_extractor

ROOT = Path(__file__).parents[1]
PACKET = ROOT / "fixtures" / "cases" / "case_002" / "docs"
NEW_EVIDENCE = ROOT / "fixtures" / "cases" / "case_001" / "docs" / "04_followup_visit.txt"
ICON = {
    "supported": "[ OK ]",
    "insufficient": "[INSF]",
    "not_found": "[MISS]",
    "conflicting": "[CONF]",
    "needs_review": "[ ?? ]",
    "not_applicable": "[ -- ]",
}


def _ok(response: Any, *codes: int) -> dict[str, Any]:
    if response.status_code not in codes:
        raise SystemExit(f"{response.request.method} {response.request.url}: {response.text}")
    data: dict[str, Any] = response.json()
    return data


def _work() -> int:
    settings = get_settings()
    with checkpointer(settings.checkpoint_db_url.get_secret_value()) as saver:
        worker = Worker(get_sessionmaker(), settings, saver, make_extractor(settings))
        return worker.run_until_idle()


def _snapshot_of(client: TestClient, run_id: str) -> dict[str, Any]:
    run = _ok(client.get(f"/runs/{run_id}"), 200)
    reviews = _ok(client.get(f"/runs/{run_id}/reviews"), 200)
    return {
        "status": run["status"],
        "review_status": run["review_status"],
        "manifest": [(d["document_id"], d["sha256"]) for d in run["manifest"]],
        "findings": [(f["id"], f["requirement_key"], f["status"]) for f in run["findings"]],
        "actions": [(a["seq"], a["action"], a["reason"]) for a in reviews["actions"]],
        "reports": [r["content_hash"] for r in _ok(client.get(f"/runs/{run_id}/reports"), 200)],
    }


def main() -> None:
    settings = get_settings()
    client = TestClient(create_app(settings))
    confirmed = [
        p for p in _ok(client.get("/policy-versions"), 200) if p["review_status"] == "confirmed"
    ]
    if not confirmed:
        raise SystemExit("No confirmed policy: run `uv run python scripts/seed.py` first.")

    ref = f"SYN-M6-{uuid.uuid4().hex[:6].upper()}"
    case = _ok(
        client.post(
            "/cases",
            json={
                "synthetic_patient_ref": ref,
                "procedure": "knee_mri",
                "laterality": "left",
                "request_date": "2026-11-10",
                "selected_pathway": "non_injury_persistent_pain",
                "policy_version_id": confirmed[0]["id"],
            },
        ),
        201,
    )
    files = [("files", (p.name, p.read_bytes())) for p in sorted(PACKET.iterdir())]
    _ok(client.post(f"/cases/{case['id']}/documents", files=files), 200, 201)
    print(f"1. Case {ref} created with {len(files)} documents.")

    run_id = _ok(client.post(f"/cases/{case['id']}/runs", json={}), 202)["run_id"]
    _work()
    run = _ok(client.get(f"/runs/{run_id}"), 200)
    print(f"2. Run {run_id}: {run['status']} (the graph is paused at the review interrupt)")
    findings = {f["requirement_key"]: f for f in run["findings"]}
    for key, finding in findings.items():
        if "." in key:
            print(f"     {ICON[finding['status']]} {key:<5} {finding['explanation'][:90]}")

    target = next(
        (k for k in ("NI.3", "NI.2") if findings.get(k, {}).get("status") != "supported"), None
    )
    if target is None:
        raise SystemExit("Expected an unsupported requirement in the case_002 packet.")
    action = _ok(
        client.post(
            f"/findings/{findings[target]['id']}/reviews",
            json={
                "reviewer_ref": "reviewer:demo",
                "action": "override",
                "new_status": "supported",
                "reason": "Reviewer located the documentation in the referral packet.",
                "event_key": f"scenario-{run_id}-override",
            },
        ),
        201,
    )
    print(f"3. Override {target}: {findings[target]['status']} -> supported (seq {action['seq']})")

    key = f"scenario-{run_id}-finalize"
    queued = _ok(
        client.post(f"/runs/{run_id}/resume", json={"intent": "finalize", "idempotency_key": key}),
        202,
    )
    again = _ok(
        client.post(f"/runs/{run_id}/resume", json={"intent": "finalize", "idempotency_key": key}),
        202,
    )
    if again["job_id"] != queued["job_id"]:
        raise SystemExit("A duplicate resume created a second job: this must never happen.")
    _work()
    report = _ok(client.get(f"/runs/{run_id}/report"), 200)
    print(
        f"4. Finalized at cutoff seq {report['review_cutoff_seq']}: "
        f"review status {report['review_status']} "
        f"(a duplicate resume reused job {queued['job_id'][:8]})"
    )
    for item in report["reviewed_findings"]:
        if "." not in item["requirement_key"]:
            continue
        changed = (
            f" (was {item['original_status']})"
            if item["original_status"] != item["effective_status"]
            else ""
        )
        print(
            f"     {ICON[item['effective_status']]} {item['requirement_key']:<5} "
            f"{item['review_marker']}{changed}"
        )
    open_keys = ", ".join(i["requirement_key"] for i in report["open_items"]) or "none"
    print(f"   Unresolved items: {open_keys}")
    for snap in _ok(client.get(f"/runs/{run_id}/reports"), 200):
        print(
            f"   snapshot {snap['kind']:<8} {snap['format']:<4} "
            f"cutoff {snap['review_cutoff_seq']:<4} sha256 {snap['content_hash']}"
        )
    html = client.get(f"/runs/{run_id}/report", params={"format": "html"})
    digest = hashlib.sha256(html.content).hexdigest()
    print(f"   HTML report served: {len(html.content)} bytes, sha256 {digest}")

    before = _snapshot_of(client, run_id)
    files = [("files", (NEW_EVIDENCE.name, NEW_EVIDENCE.read_bytes()))]
    _ok(client.post(f"/cases/{case['id']}/documents", files=files), 200, 201)
    new_run = _ok(client.post(f"/cases/{case['id']}/runs", json={}), 202)["run_id"]
    _work()
    print(
        f"5. Added {NEW_EVIDENCE.name}; new run {new_run}: "
        f"{_ok(client.get(f'/runs/{new_run}'), 200)['status']}, "
        f"{len(_ok(client.get(f'/runs/{new_run}'), 200)['manifest'])} documents"
    )
    after = _snapshot_of(client, run_id)
    print(f"6. Old run unchanged (manifest, findings, reviews, report hashes): {before == after}")
    if before != after:
        raise SystemExit("The old run changed: this must never happen (FR-23).")


if __name__ == "__main__":
    main()
