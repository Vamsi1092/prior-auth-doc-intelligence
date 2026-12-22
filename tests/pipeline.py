"""Test helpers: seed sample cases and drive the worker in-process against a database."""

import json
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from priorauth.config import Settings
from priorauth.domain.enums import CaseLaterality, Pathway, Procedure
from priorauth.llm.demo import DemoExtractor
from priorauth.services import cases, documents
from priorauth.storage import LocalStorage
from priorauth.worker.main import Worker, checkpointer

ROOT = Path(__file__).parents[1]
CASES_DIR = ROOT / "fixtures" / "cases"


def checkpoint_url(sqlalchemy_url: str) -> str:
    """The checkpointer's libpq URL for the same database, with `search_path=langgraph`."""
    url = sqlalchemy_url.replace("postgresql+psycopg://", "postgresql://", 1)
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}options=-csearch_path%3Dlanggraph"


def run_worker(
    session_factory: sessionmaker[Session], settings: Settings, database_url: str
) -> int:
    """Process every queued job with the demo extractor, then return the number processed."""
    with checkpointer(checkpoint_url(database_url)) as saver:
        worker = Worker(
            session_factory,
            settings,
            saver,
            DemoExtractor(settings.fixtures_dir),
            owner="test-worker",
        )
        return worker.run_until_idle()


@dataclass(frozen=True)
class SeededCase:
    case_key: str
    case_id: str
    labels: dict[str, Any]


def labels_for(case_key: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(
        (CASES_DIR / case_key / "labels.json").read_text(encoding="utf-8")
    )
    return data


def seed_case(
    session_factory: sessionmaker[Session],
    settings: Settings,
    policy_version_id: str,
    case_key: str,
) -> SeededCase:
    """Create the sample case and upload its documents, as `scripts/seed.py` does."""
    labels = labels_for(case_key)
    meta = labels["case"]
    storage = LocalStorage(settings.storage_dir)
    with session_factory() as session:
        case = cases.create_case(
            session,
            cases.NewCase(
                synthetic_patient_ref=meta["patient_ref"],
                procedure=Procedure.KNEE_MRI,
                laterality=CaseLaterality(meta["laterality"]),
                request_date=date.fromisoformat(meta["request_date"]),
                selected_pathway=Pathway(meta["pathway"]),
                policy_version_id=uuid.UUID(policy_version_id),
            ),
        )
        files = [
            (p.name, p.read_bytes()) for p in sorted((CASES_DIR / case_key / "docs").iterdir())
        ]
        documents.upload_documents(session, storage, settings, case.id, files)
        return SeededCase(case_key=case_key, case_id=str(case.id), labels=labels)
