import uuid

from fastapi import APIRouter

from priorauth.api.deps import SessionDep
from priorauth.api.schemas import (
    PolicyReviewRequest,
    PolicyVersionDetail,
    PolicyVersionSummary,
    RequirementNode,
)
from priorauth.db.models import PolicyRequirement, PolicyVersion
from priorauth.services import policies

router = APIRouter(prefix="/policy-versions", tags=["policies"])


def _tree(rows: list[PolicyRequirement]) -> RequirementNode:
    nodes = {
        row.id: RequirementNode(
            id=row.id,
            key=row.key,
            node_type=row.node_type,
            description=row.description,
            rule_config=row.rule_config,
            source_locator=row.source_locator,
            clarification_question=row.clarification_question,
        )
        for row in rows
    }
    root: RequirementNode | None = None
    for row in rows:  # ordered by ordinal (pre-order), so children keep policy order
        if row.parent_id is None:
            root = nodes[row.id]
        else:
            nodes[row.parent_id].children.append(nodes[row.id])
    if root is None:
        raise ValueError("policy version has no root requirement")
    return root


def _detail(session: SessionDep, version: PolicyVersion) -> PolicyVersionDetail:
    summary = PolicyVersionSummary.model_validate(version)
    return PolicyVersionDetail(
        **summary.model_dump(),
        source_url=version.source_url,
        retrieved_at=version.retrieved_at,
        source_hash=version.source_hash,
        scope=version.scope,
        reviewer_ref=version.reviewer_ref,
        reviewed_at=version.reviewed_at,
        requirements=_tree(policies.get_requirements(session, version.id)),
    )


@router.get("", response_model=list[PolicyVersionSummary])
def list_policy_versions(session: SessionDep) -> list[PolicyVersion]:
    return policies.list_versions(session)


@router.get("/{version_id}", response_model=PolicyVersionDetail)
def get_policy_version(version_id: uuid.UUID, session: SessionDep) -> PolicyVersionDetail:
    return _detail(session, policies.get_version(session, version_id))


@router.post("/{version_id}/review", response_model=PolicyVersionDetail)
def review_policy_version(
    version_id: uuid.UUID, body: PolicyReviewRequest, session: SessionDep
) -> PolicyVersionDetail:
    version = policies.review_version(
        session, version_id, decision=body.decision, reviewer_ref=body.reviewer_ref
    )
    return _detail(session, version)
