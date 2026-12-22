"""Policy versions (FR-06, FR-07): import from a validated `Policy`, inspect, confirm.

A version's identity includes its config hash (SHA-256 of the canonical JSON of the validated
policy), not only its name. Confirmed versions are immutable; the database enforces it with
triggers, and this service turns violations into 409s.
"""

import hashlib
import json
import uuid
from datetime import UTC, date, datetime
from enum import Enum
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from priorauth.db.models import PolicyRequirement, PolicyVersion
from priorauth.domain.enums import NodeType, PolicyMode, PolicyReviewStatus
from priorauth.domain.policy import AllGroup, AnyGroup, ApplicabilityGate, Leaf, Policy
from priorauth.errors import AppError, ErrorCode


def _canonical(value: Any) -> Any:
    if isinstance(value, frozenset | set):
        return sorted(_canonical(v) for v in value)
    if isinstance(value, tuple | list):
        return [_canonical(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _canonical(v) for k, v in value.items()}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, date):
        return value.isoformat()
    return value


def canonical_config(policy: Policy) -> dict[str, Any]:
    """The policy as plain JSON data with deterministic ordering (sets sorted)."""
    data: dict[str, Any] = _canonical(policy.model_dump(mode="python"))
    return data


def config_hash(policy: Policy) -> str:
    payload = json.dumps(canonical_config(policy), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _node_row(node: Any) -> tuple[NodeType, dict[str, Any]]:
    if isinstance(node, Leaf):
        return NodeType.PREDICATE, _canonical(node.predicate.model_dump(mode="python"))
    if isinstance(node, ApplicabilityGate):
        return NodeType.APPLICABILITY, _canonical(node.condition.model_dump(mode="python"))
    if isinstance(node, AllGroup):
        return NodeType.ALL, {}
    if isinstance(node, AnyGroup):
        return NodeType.ANY, {}
    raise TypeError(f"unknown node type {type(node).__name__}")


def import_policy(
    session: Session,
    policy: Policy,
    *,
    source_bytes: bytes,
    mode: PolicyMode = PolicyMode.FICTIONAL_DEMO,
    confirm_as: str | None = None,
) -> PolicyVersion:
    """Store a policy version and its requirement tree. Idempotent on (payer, number, hash)."""
    digest = config_hash(policy)
    existing = session.scalars(
        select(PolicyVersion).where(
            PolicyVersion.payer == policy.meta.payer,
            PolicyVersion.policy_number == policy.meta.policy_id,
            PolicyVersion.config_hash == digest,
        )
    ).one_or_none()
    if existing is not None:
        return existing

    try:
        version = PolicyVersion(
            id=uuid.uuid4(),
            payer=policy.meta.payer,
            policy_number=policy.meta.policy_id,
            version=policy.meta.version,
            title=policy.meta.title,
            mode=mode,
            source_url=policy.meta.source_locator,
            retrieved_at=policy.meta.retrieval_date,
            effective_date=policy.meta.effective_date,
            source_hash=hashlib.sha256(source_bytes).hexdigest(),
            config_hash=digest,
            config=canonical_config(policy),
            scope={
                "procedure": "knee_mri",
                "supported_pathways": sorted(p.value for p in policy.meta.supported_pathways),
            },
            review_status=PolicyReviewStatus.PROPOSED,
        )
        session.add(version)
        session.flush()

        ids: dict[str, uuid.UUID] = {}
        parents: dict[str, str] = {}
        for node in policy.walk():
            for child in policy.children(node.id):
                parents[child] = node.id
        for ordinal, node in enumerate(policy.walk()):
            node_type, rule_config = _node_row(node)
            ids[node.id] = uuid.uuid4()
            parent_key = parents.get(node.id)
            session.add(
                PolicyRequirement(
                    id=ids[node.id],
                    policy_version_id=version.id,
                    parent_id=ids[parent_key] if parent_key else None,
                    key=node.id,
                    node_type=node_type,
                    description=node.title,
                    rule_config=rule_config,
                    source_locator={"ref": node.source_ref} if node.source_ref else {},
                    clarification_question=getattr(node, "clarification_question", None),
                    ordinal=ordinal,
                )
            )
            session.flush()  # parents before children (composite FK)

        if confirm_as is not None:
            version.review_status = PolicyReviewStatus.CONFIRMED
            version.reviewer_ref = confirm_as
            version.reviewed_at = datetime.now(UTC)
        session.commit()
    except BaseException:
        session.rollback()
        raise
    return version


def list_versions(session: Session) -> list[PolicyVersion]:
    stmt = select(PolicyVersion).order_by(
        PolicyVersion.policy_number, PolicyVersion.version, PolicyVersion.created_at
    )
    return list(session.scalars(stmt))


def get_version(session: Session, version_id: uuid.UUID) -> PolicyVersion:
    version = session.get(PolicyVersion, version_id)
    if version is None:
        raise AppError(ErrorCode.NOT_FOUND, "Policy version not found.")
    return version


def get_requirements(session: Session, version_id: uuid.UUID) -> list[PolicyRequirement]:
    stmt = (
        select(PolicyRequirement)
        .where(PolicyRequirement.policy_version_id == version_id)
        .order_by(PolicyRequirement.ordinal)
    )
    return list(session.scalars(stmt))


def review_version(
    session: Session,
    version_id: uuid.UUID,
    *,
    decision: Literal["confirm", "reject"],
    reviewer_ref: str,
) -> PolicyVersion:
    version = get_version(session, version_id)
    if version.review_status is not PolicyReviewStatus.PROPOSED:
        raise AppError(
            ErrorCode.CONFLICT,
            f"Policy version is already {version.review_status.value}; reviewed versions are "
            "immutable. Create a new version instead.",
        )
    try:
        version.review_status = (
            PolicyReviewStatus.CONFIRMED if decision == "confirm" else PolicyReviewStatus.REJECTED
        )
        version.reviewer_ref = reviewer_ref
        version.reviewed_at = datetime.now(UTC)
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        if "IMMUTABLE" in str(exc.orig):
            raise AppError(ErrorCode.CONFLICT, "Policy version is immutable.") from None
        raise
    return version


def load_policy(version: PolicyVersion) -> Policy:
    """Rebuild the validated domain policy from a stored version."""
    return Policy.model_validate(version.config)
