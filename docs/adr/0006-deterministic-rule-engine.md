# 0006. Deterministic rule engine with ALL/ANY precedence

- **Status:** Accepted (2026-12-17, plan decision D6; M1 refinements approved 2026-12-22)

## Context

Requirement statuses must be exact, testable and explainable (FR-16), and the LLM must never judge. A policy is a tree of leaves, `all`/`any` groups and applicability gates; group status needs a fixed precedence when children disagree.

## Decision

`domain/rules.py` evaluates a Pydantic-validated policy tree using a closed set of registered predicates (no `eval`, no expression strings). Precedence (plan §5.7):

- `all`: supported only if every applicable child is; otherwise the first of `conflicting`, `needs_review`, `not_found`, `insufficient`.
- `any`: supported if any child is; otherwise the first of `needs_review`, `conflicting`, `insufficient`, `not_found`.
- Gates: unknown applicability gives `needs_review`, never `not_applicable`. Coverage rule: unreadable documents turn `not_found`/`insufficient` into `needs_review`.

M1 refinements: within a leaf, an ambiguous fact (`needs_review`) outranks a merely unmet one (`insufficient`); a fact is ambiguous only if resolving it could make it pass; a month is 28 days and durations are never summed across facts; an opposite-side note alone makes laterality `conflicting`; a negated fact is contextual and never contradicts.

## Consequences

- Statuses are reproducible and explainable; hypothesis property tests lock the semantics in.
- Changing precedence changes every group finding, so it is a versioned decision, not a tweak.
