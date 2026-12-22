# 0008. A Postgres job queue instead of Redis/Celery

- **Status:** Accepted (2026-12-17, plan §3.3; implemented in M4)

## Context

Runs take seconds to minutes and must survive worker crashes. The usual answer (Redis + Celery) adds two moving parts. Postgres is already required and supports atomic row claiming.

## Decision

`workflow_jobs` (actions `start`, `resume`, `recover`) in `services/jobs.py`:

- Claim with `SELECT … FOR UPDATE SKIP LOCKED`; a claim is a lease (`lease_owner`, `lease_expires_at`).
- An expired lease is re-claimed with `attempts + 1`; past `max_attempts` the run fails with `RECOVERY_EXHAUSTED`.
- Complete/fail/extend only for the current lease owner of a running job (fencing).
- Partial unique indexes: one active job per run, one active run per case; unique `idempotency_key`.
- Enqueuing joins the caller's transaction, so a run and its job commit together.

## Consequences

- No extra service; the queue is transactional with the data it drives.
- Throughput is bounded by Postgres polling, which is far beyond this project's needs.
- Revisit only with a measured need and the user's agreement (CLAUDE.md rule 9).
