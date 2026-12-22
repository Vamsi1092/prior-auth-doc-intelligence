"""Seed policies and the five synthetic sample cases. Safe to run repeatedly (idempotent).

    docker compose up -d db
    uv run alembic upgrade head
    uv run python scripts/seed.py

Seeds:
- DHP-RAD-014 v1 (fictional), confirmed by "seed:policy-maintainer";
- DHP-RAD-014 v2, a *proposed* revision (X-ray window 90 days) that cannot be analyzed until a
  maintainer confirms it, to demonstrate the confirmation gate (plan A12);
- cases SYN-0001..SYN-0005 with their documents uploaded through the normal intake path.
"""

from pathlib import Path

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from priorauth.config import get_settings
from priorauth.db.models import Case
from priorauth.db.session import get_engine
from priorauth.domain.enums import CaseLaterality, Procedure
from priorauth.domain.policy import Policy
from priorauth.services import cases, documents, policies
from priorauth.storage import LocalStorage
from priorauth.synthetic.generate import CASES_DIR, load_spec

ROOT = Path(__file__).parents[1]
_ORDER_SIDES = {side.value for side in CaseLaterality}
POLICY_PATH = ROOT / "fixtures" / "policies" / "demo_knee_mri_v1.yaml"


def proposed_revision(policy: Policy) -> Policy:
    data = policy.model_dump(mode="json")
    data["meta"]["version"] = 2
    for node in data["nodes"]:
        if node["id"] == "NI.4":
            node["predicate"]["max_days"] = 90
            node["title"] = "Knee radiograph within 90 days before the request"
    return Policy.model_validate(data)


def main() -> None:
    settings = get_settings()
    storage = LocalStorage(settings.storage_dir)
    source = POLICY_PATH.read_bytes()
    policy = Policy.model_validate(yaml.safe_load(source))

    with Session(get_engine(), expire_on_commit=False) as session:
        v1 = policies.import_policy(
            session, policy, source_bytes=source, confirm_as="seed:policy-maintainer"
        )
        v2 = policies.import_policy(
            session, proposed_revision(policy), source_bytes=source + b"\n# proposed v2\n"
        )
        print(f"policy {v1.policy_number} v{v1.version}: {v1.review_status.value} ({v1.id})")
        print(f"policy {v2.policy_number} v{v2.version}: {v2.review_status.value} ({v2.id})")

        for case_dir in sorted(p for p in CASES_DIR.iterdir() if (p / "spec.yaml").exists()):
            spec = load_spec(case_dir)
            ref = spec.case.patient_ref
            existing = session.scalars(
                select(Case).where(Case.synthetic_patient_ref == ref)
            ).first()
            if existing is not None:
                print(f"{ref}: already seeded ({existing.id})")
                session.rollback()
                continue
            # Some evaluation cases test inputs the app deliberately cannot accept (no pathway
            # selected, an order without a side). They exist for offline evaluation only.
            if spec.case.pathway is None or spec.case.laterality.value not in _ORDER_SIDES:
                print(
                    f"{ref}: skipped (evaluation-only case: the app requires a pathway and "
                    "an order side)"
                )
                session.rollback()
                continue
            case = cases.create_case(
                session,
                cases.NewCase(
                    synthetic_patient_ref=ref,
                    procedure=Procedure.KNEE_MRI,
                    laterality=CaseLaterality(spec.case.laterality.value),
                    request_date=spec.case.request_date,
                    selected_pathway=spec.case.pathway,
                    policy_version_id=v1.id,
                ),
            )
            files = [(p.name, p.read_bytes()) for p in sorted((case_dir / "docs").iterdir())]
            outcomes = documents.upload_documents(session, storage, settings, case.id, files)
            summary = ", ".join(
                f"{o.filename}={o.processing_status.value if o.processing_status else o.outcome}"
                for o in outcomes
            )
            print(f"{ref}: case {case.id} - {summary}")


if __name__ == "__main__":
    main()
