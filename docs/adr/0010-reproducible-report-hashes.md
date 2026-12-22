# 0010. Reports contain only immutable fields, so their hashes reproduce

- **Status:** Accepted (2026-12-22, M6)

## Context

FR-27 requires that a stored report can be proven unchanged. A SHA-256 is only meaningful if regenerating the report yields the same bytes. Run status, review status and completion time keep moving after finalization; a wall-clock `generated_at` would change on every render.

## Decision

`reports/render.py` builds a report from immutable data only: run identity, manifest, validated facts, original findings, the policy version and review actions with `seq <= cutoff`. No moving fields, no `generated_at`, every list sorted by a stable key, canonical JSON. `finalize_report` stores an `original` (cutoff 0) and a `reviewed` (cutoff N) snapshot as JSON and HTML under content-hash keys (`reports/{run_id}/{sha256}.{format}`), idempotently (`ON CONFLICT DO NOTHING`).

## Consequences

- Regenerating a report at its recorded cutoff reproduces its hash byte for byte, even after later review actions (integration-tested).
- Current run/review status is shown by the API and UI, not inside the report file.
- `PIPELINE_VERSION` became "2" with the new node; older checkpoints are refused.
