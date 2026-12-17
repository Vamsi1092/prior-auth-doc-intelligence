"""Policy schema and structural validator (FR-07, FR-08).

A policy is a flat list of nodes that reference their children by ID, plus a root ID:

- `all` / `any` groups with at least one child,
- `applicability` gates on a case field, with exactly one child,
- `leaf` requirements with one predicate from a closed, registered set.

There are no expression strings and nothing is ever evaluated dynamically. Every predicate
validates its own parameters (strict types, no unknown keys), and the structural validator
rejects duplicate IDs, a missing root, dangling references, cycles, shared children and
unreachable nodes, reporting all problems at once.
"""

from collections.abc import Iterator, Mapping
from datetime import date
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    StrictBool,
    StrictInt,
    model_validator,
)

from priorauth.domain.enums import FactType, ImagingModality, Pathway, TemporalState

NodeId = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_.\-]*$", max_length=64)]


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# ------------------------------------------------------------------ predicates (closed set)


class FactPresent(_Strict):
    """A non-negated fact of this type exists, optionally constrained by site and time."""

    name: Literal["fact_present"]
    fact_type: FactType
    body_site: str | None = None
    temporal_states: frozenset[TemporalState] | None = None  # None: any temporal state
    require_known_response: StrictBool = False


class ExplicitDurationAtLeast(_Strict):
    """A single fact states, explicitly, a duration of at least `min_days`."""

    name: Literal["explicit_duration_at_least"]
    fact_type: FactType
    min_days: StrictInt = Field(ge=1)
    temporal_states: frozenset[TemporalState] = Field(min_length=1)
    body_site: str | None = None


class EventWithinDaysBeforeRequest(_Strict):
    """An explicitly dated event happened 0..max_days before the request date."""

    name: Literal["event_within_days_before_request"]
    fact_type: FactType
    max_days: StrictInt = Field(ge=0)
    imaging_modality: ImagingModality | None = None
    body_site: str | None = None


class LateralityConsistent(_Strict):
    """Side-bearing facts agree with the side on the order (the case's laterality)."""

    name: Literal["laterality_consistent"]
    fact_types: frozenset[FactType] = Field(min_length=1)
    body_site: str | None = None


Predicate = Annotated[
    FactPresent | ExplicitDurationAtLeast | EventWithinDaysBeforeRequest | LateralityConsistent,
    Field(discriminator="name"),
]

# ------------------------------------------------------------------ nodes


class _NodeBase(_Strict):
    id: NodeId
    title: str = Field(min_length=1)
    source_ref: str | None = None  # where in the source policy this requirement comes from


class AllGroup(_NodeBase):
    kind: Literal["all"]
    children: tuple[NodeId, ...] = Field(min_length=1)


class AnyGroup(_NodeBase):
    kind: Literal["any"]
    children: tuple[NodeId, ...] = Field(min_length=1)


class PathwayCondition(_Strict):
    case_field: Literal["pathway"]
    equals: Pathway


class ApplicabilityGate(_NodeBase):
    kind: Literal["applicability"]
    condition: PathwayCondition
    child: NodeId


class Leaf(_NodeBase):
    kind: Literal["leaf"]
    predicate: Predicate
    clarification_question: str | None = None


Node = Annotated[AllGroup | AnyGroup | ApplicabilityGate | Leaf, Field(discriminator="kind")]


class PolicyMeta(_Strict):
    policy_id: str = Field(min_length=1)
    version: StrictInt = Field(ge=1)
    title: str = Field(min_length=1)
    payer: str = Field(min_length=1)
    source_locator: str | None = None
    retrieval_date: date | None = None
    effective_date: date | None = None  # stays None when the source does not state one
    supported_pathways: frozenset[Pathway] = Field(min_length=1)


def _child_ids(node: Node) -> tuple[str, ...]:
    if isinstance(node, AllGroup | AnyGroup):
        return node.children
    if isinstance(node, ApplicabilityGate):
        return (node.child,)
    return ()


class Policy(_Strict):
    meta: PolicyMeta
    root: NodeId
    nodes: tuple[Node, ...] = Field(min_length=1)

    _index: dict[str, Node] = PrivateAttr(default_factory=dict)

    @model_validator(mode="after")
    def _check_structure(self) -> Self:
        problems = _structural_problems(self.root, self.nodes)
        if problems:
            raise ValueError("invalid policy structure: " + "; ".join(problems))
        self._index = {node.id: node for node in self.nodes}
        return self

    def node(self, node_id: str) -> Node:
        return self._index[node_id]

    def children(self, node_id: str) -> tuple[str, ...]:
        return _child_ids(self._index[node_id])

    def walk(self) -> Iterator[Node]:
        """Nodes in depth-first pre-order from the root (the order findings are reported in)."""
        stack = [self.root]
        while stack:
            node = self._index[stack.pop()]
            yield node
            stack.extend(reversed(_child_ids(node)))


def _structural_problems(root: str, nodes: tuple[Node, ...]) -> list[str]:
    problems: list[str] = []

    index: dict[str, Node] = {}
    for node in nodes:
        if node.id in index:
            problems.append(f"duplicate node id '{node.id}'")
        index[node.id] = node

    if root not in index:
        problems.append(f"root '{root}' is not a defined node")

    parents: dict[str, list[str]] = {}
    for node in nodes:
        for child in _child_ids(node):
            if child not in index:
                problems.append(f"node '{node.id}' references unknown node '{child}'")
            parents.setdefault(child, []).append(node.id)

    for child, owners in parents.items():
        if len(owners) > 1:
            problems.append(f"node '{child}' has more than one parent: {sorted(owners)}")
    if root in parents:
        problems.append(f"root '{root}' must not be a child of another node")

    problems.extend(_cycle_problems(index))

    if root in index:
        reachable = _reachable(root, index)
        unreachable = sorted(set(index) - reachable)
        if unreachable:
            problems.append(f"unreachable nodes: {unreachable}")

    return problems


def _cycle_problems(index: Mapping[str, Node]) -> list[str]:
    white, grey, black = 0, 1, 2
    colour = dict.fromkeys(index, white)
    problems: list[str] = []

    def visit(node_id: str, path: list[str]) -> None:
        colour[node_id] = grey
        for child in _child_ids(index[node_id]):
            if child not in index:
                continue  # reported as a dangling reference
            if colour[child] == grey:
                cycle = [*path[path.index(child) :], child]
                problems.append(f"cycle: {' -> '.join(cycle)}")
            elif colour[child] == white:
                visit(child, [*path, child])
        colour[node_id] = black

    for node_id in index:
        if colour[node_id] == white:
            visit(node_id, [node_id])
    return problems


def _reachable(root: str, index: Mapping[str, Node]) -> set[str]:
    seen: set[str] = set()
    stack = [root]
    while stack:
        node_id = stack.pop()
        if node_id in seen or node_id not in index:
            continue
        seen.add(node_id)
        stack.extend(_child_ids(index[node_id]))
    return seen
