# 0007. Database-enforced case isolation and immutability

- **Status:** Accepted (2026-12-17, plan decision D7; implemented in migrations 0001–0003)

## Context

Two guarantees are central to trust: evidence from one case can never appear in another, and history (segments, manifests, findings, reviews, reports) is never rewritten. Application-level checks alone can be bypassed by a single buggy query.

## Decision

- **Composite foreign keys** carry `case_id` / `run_id` / `policy_version_id` through every link (`run_documents`, `extracted_facts`, `findings`, `finding_evidence`, `review_actions`, `policy_requirements`), so a cross-case or cross-run link violates a constraint.
- **Triggers:** `forbid_mutation()` on `document_segments`, `run_documents`, `findings`, `finding_evidence`, `review_actions`, `report_snapshots`; guards freezing confirmed `policy_versions`/`policy_requirements`, validated `extracted_facts`, and the identity columns of `analysis_runs`.
- Extras beyond the PRD's 13 tables: `run_events`, `review_actions.seq`, `cases.scope_status`, a `SYN-` CHECK on patient refs.

## Consequences

- Isolation and immutability are properties of the schema; integration tests prove each block.
- New evidence means a new run; corrections are new review actions, never updates.
- Test cleanup uses `TRUNCATE` (row triggers do not fire). The constraints must never be weakened.
