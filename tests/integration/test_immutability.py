"""Database-enforced invariants (plan §4.4, §4.5): each block is proven, not assumed."""

import uuid

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from priorauth.db.models import DocumentSegment, PolicyRequirement
from priorauth.domain.enums import NodeType
from priorauth.services import policies
from tests.builders import demo_policy

pytestmark = pytest.mark.integration


def _case_and_document(engine: Engine, policy_id: str) -> tuple[uuid.UUID, uuid.UUID]:
    case_id, doc_id = uuid.uuid4(), uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO cases (id, synthetic_patient_ref, procedure, laterality, "
                "request_date, policy_version_id, selected_pathway, scope_status) VALUES "
                "(:id, 'SYN-0001', 'knee_mri', 'left', '2026-11-01', :p, "
                "'non_injury_persistent_pain', 'supported')"
            ),
            {"id": case_id, "p": policy_id},
        )
        conn.execute(
            text(
                "INSERT INTO documents (id, case_id, original_filename, storage_key, sha256, "
                "media_type, size_bytes, processing_status, extraction_version, warnings) VALUES "
                "(:id, :c, 'a.txt', :k, :h, 'text/plain', 1, 'processed', 'v1', '[]')"
            ),
            {"id": doc_id, "c": case_id, "k": f"k/{doc_id}", "h": "0" * 64},
        )
    return case_id, doc_id


def test_segments_cannot_be_updated_or_deleted(
    engine: Engine, session_factory: sessionmaker[Session], confirmed_policy_id: str
) -> None:
    _, doc_id = _case_and_document(engine, confirmed_policy_id)
    with session_factory() as session, session.begin():
        session.add(
            DocumentSegment(
                id=uuid.uuid4(),
                document_id=doc_id,
                extraction_version="v1",
                ordinal=0,
                section_label="section 1",
                canonical_text="left knee pain",
                doc_char_start=0,
                doc_char_end=14,
                text_hash="0" * 64,
            )
        )

    for statement in [
        "UPDATE document_segments SET canonical_text = 'right knee pain'",
        "DELETE FROM document_segments",
    ]:
        with pytest.raises(DBAPIError, match="IMMUTABLE"), engine.begin() as conn:
            conn.execute(text(statement))


def test_confirmed_policy_version_cannot_be_changed(
    engine: Engine, confirmed_policy_id: str
) -> None:
    with pytest.raises(DBAPIError, match="IMMUTABLE"), engine.begin() as conn:
        conn.execute(
            text("UPDATE policy_versions SET title = 'edited' WHERE id = :id"),
            {"id": confirmed_policy_id},
        )


def test_confirmed_policy_requirements_cannot_be_added_or_changed(
    engine: Engine, session_factory: sessionmaker[Session], confirmed_policy_id: str
) -> None:
    with pytest.raises(DBAPIError, match="IMMUTABLE"), engine.begin() as conn:
        conn.execute(text("UPDATE policy_requirements SET description = 'x' WHERE key = 'NI.2'"))
    with (
        pytest.raises(DBAPIError, match="IMMUTABLE"),
        session_factory() as session,
        session.begin(),
    ):
        session.add(
            PolicyRequirement(
                policy_version_id=uuid.UUID(confirmed_policy_id),
                key="NI.6",
                node_type=NodeType.PREDICATE,
                description="sneaky extra rule",
                rule_config={},
                source_locator={},
                ordinal=99,
            )
        )


def test_requirement_parent_must_be_in_the_same_version(
    engine: Engine, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as session:
        draft = policies.import_policy(session, demo_policy(), source_bytes=b"draft")
    other_version_parent = uuid.uuid4()
    with pytest.raises(IntegrityError), session_factory() as session, session.begin():
        session.add(
            PolicyRequirement(
                policy_version_id=draft.id,
                parent_id=other_version_parent,
                key="X",
                node_type=NodeType.PREDICATE,
                description="orphan",
                rule_config={},
                source_locator={},
                ordinal=50,
            )
        )


def test_patient_ref_must_be_synthetic_in_the_database(
    engine: Engine, confirmed_policy_id: str
) -> None:
    with pytest.raises(IntegrityError, match="synthetic_patient_ref"), engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO cases (id, synthetic_patient_ref, procedure, laterality, "
                "request_date, policy_version_id, selected_pathway, scope_status) VALUES "
                "(gen_random_uuid(), 'MRN-0001', 'knee_mri', 'left', '2026-11-01', :p, "
                "'non_injury_persistent_pain', 'supported')"
            ),
            {"p": confirmed_policy_id},
        )


def test_failed_document_requires_an_error_code(engine: Engine, confirmed_policy_id: str) -> None:
    case_id, _ = _case_and_document(engine, confirmed_policy_id)
    with pytest.raises(IntegrityError, match="failed_has_error_code"), engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO documents (id, case_id, original_filename, storage_key, sha256, "
                "media_type, size_bytes, processing_status, extraction_version, warnings) VALUES "
                "(gen_random_uuid(), :c, 'b.pdf', 'k/b', :h, 'application/pdf', 1, 'failed', "
                "'v1', '[]')"
            ),
            {"c": case_id, "h": "1" * 64},
        )
