# Architecture

How the system is built today (P0, milestones M0–M6). This page is the overview; the reasoning and the full detail live in [`TECHNICAL_PLAN.md`](TECHNICAL_PLAN.md), and the decisions are recorded as [ADRs](adr/README.md).

**One-line summary:** an API records cases and documents, a worker runs a LangGraph pipeline in which an LLM *only reads* (it returns facts with verbatim quotes), deterministic Python *judges* (it verifies citations and applies the policy rules), the run pauses for a human reviewer, and the result is an immutable, hash-addressed report.

Think of it like a court clerk and a judge: the clerk (the LLM) pulls out passages and says "page 3 says this", the judge (Python) checks that the passage really is on page 3 and then applies the written rules. The clerk never sees the rule book.

---

## 1. Components

```mermaid
flowchart LR
    subgraph host["Local machine (ports bound to 127.0.0.1)"]
        UI["React web app<br/>web/ (HTTP only)"]
        API["FastAPI<br/>api/ → services/"]
        W["Worker<br/>worker/ + graph/"]
        DB[("PostgreSQL 18<br/>public: application tables<br/>langgraph: checkpoints")]
        FS[("File storage<br/>uploads + report files")]
    end
    X["FactExtractor<br/>demo fixtures, or Anthropic<br/>behind a record/replay cache"]
    UI -- "HTTP/JSON" --> API
    API --> DB
    API --> FS
    W --> DB
    W --> FS
    W --> X
```

| Component | Code | Responsibility |
|---|---|---|
| API | `src/priorauth/api/` | FastAPI routes (cases, documents, policy versions, runs, reviews, reports). Routes are thin and call `services/`. Upload extracts text segments synchronously. Starting a run returns `202` and enqueues a job. |
| Services | `src/priorauth/services/` | The use cases shared by the API and the graph nodes. They own the transactions. |
| Worker | `src/priorauth/worker/` | `uv run python -m priorauth.worker [--once]`. Claims jobs from Postgres and drives the graph. The **only** component that runs the graph or calls an extractor. |
| Graph | `src/priorauth/graph/` | The LangGraph `StateGraph` (§3). One run = one thread (`thread_id = run_id`). |
| Database | `migrations/` (Alembic 0001–0003) | Application tables in `public`. LangGraph's `PostgresSaver` tables (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`) in the `langgraph` schema, created by the checkpointer via `search_path=langgraph` and invisible to Alembic. |
| File storage | `src/priorauth/storage.py` | `LocalStorage` under `STORAGE_DIR`: uploaded files, and report files keyed by content hash (`reports/{run_id}/{sha256}.{json,html}`). |
| Extractors | `src/priorauth/llm/` | `FactExtractor` interface (`base.py`). `DemoExtractor` returns labelled fixture facts for the bundled sample cases (no network). `AnthropicExtractor` (`claude-opus-5-5`, effort `medium`) wrapped in a record/replay `ResponseCache` (`off` / `read` / `read_write`). `factory.py` picks one from `EXECUTION_MODE`. |
| Pure core | `domain/`, `evidence/`, `documents/` | Policy schema and rule engine, citation validator, PDF text extraction. No database, no network. |
| Web UI | `web/` | React single-page app (Vite, TypeScript, Tailwind, shadcn/ui, TanStack Query) with API types generated from the OpenAPI schema. It talks to the API over HTTP only (`/api` proxied by Vite in development, nginx in Docker) and never touches the database. |
| Evaluation | `src/priorauth/eval/` | Offline metrics and a keyword baseline, reusing the pure functions without a database. |

**Going live with the LLM** is configuration only: set `EXECUTION_MODE=llm` and provide `ANTHROPIC_API_KEY`. Without a key, `llm` mode fails fast at startup unless `LLM_CACHE_MODE=read` (replay only, no client is even built).

---

## 2. A run's lifecycle

```mermaid
sequenceDiagram
    actor U as Coordinator / reviewer
    participant UI as React web app
    participant API as FastAPI
    participant DB as PostgreSQL
    participant W as Worker (LangGraph)
    U->>UI: create case, upload PDFs
    UI->>API: POST /cases, POST /cases/{id}/documents
    API->>DB: case, documents, immutable text segments
    U->>UI: start analysis
    UI->>API: POST /cases/{id}/runs (idempotency_key)
    API->>DB: run + immutable manifest + start job (one transaction)
    API-->>UI: 202 Accepted
    W->>DB: claim job (FOR UPDATE SKIP LOCKED, lease)
    W->>W: validate_case → extract_documents → extract_facts → validate_evidence → evaluate_requirements
    W->>DB: persist_findings: original findings, run = awaiting_review
    W->>DB: await_review: interrupt(), checkpoint saved, job succeeded
    Note over W,DB: Nothing is running now. The pause lives in Postgres,<br/>so a worker restart changes nothing.
    U->>UI: confirm / override / follow up
    UI->>API: POST /findings/{id}/reviews (event_key)
    API->>DB: append review action (seq)
    U->>UI: finish review
    UI->>API: POST /runs/{id}/resume {intent, idempotency_key}
    API->>DB: resume job with cutoff_seq
    W->>DB: claim job, check run status + checkpoint position + compatibility
    W->>W: Command(resume) → finalize_report
    W->>DB: original + reviewed report snapshots (JSON, HTML, sha256), run = completed
    UI->>API: GET /runs/{id}/report, GET /runs/{id}/reports
```

Run statuses: `queued → running → awaiting_review → completed`, or `failed` / `cancelled`. Review status is derived separately: `unreviewed`, `in_progress`, `reviewed_with_open_items`, `reviewed`. Detail: [plan §3.2](TECHNICAL_PLAN.md#32-run-lifecycle), [§4.6](TECHNICAL_PLAN.md#46-status-fields-and-state-machines).

---

## 3. The graph

Exactly as built in [`graph/builder.py`](../src/priorauth/graph/builder.py):

```mermaid
flowchart TD
    S((START)) --> VC[validate_case]
    VC -->|no errors| ED[extract_documents]
    VC -->|errors: scope, unconfirmed policy, limits| T[terminate_run]
    ED -->|at least one readable document| EF[extract_facts]
    ED -->|errors or nothing readable| T
    EF --> VE[validate_evidence]
    VE -->|invalid citations, re-extraction not yet used| EF
    VE -->|otherwise| ER[evaluate_requirements]
    ER --> PF[persist_findings]
    PF --> AR["await_review<br/>interrupt() first statement"]
    AR -->|intent = finalize| FR[finalize_report]
    AR -->|any other intent: cancel| T
    FR --> E((END))
    T --> E
```

| Node | Retry policy | What it does |
|---|---|---|
| `validate_case` | DB (3×, `OperationalError`) | Scope, confirmed policy, limits; errors route to `terminate_run`. |
| `extract_documents` | DB | Splits the manifest into readable and unreadable documents. |
| `extract_facts` | Provider (2×, backoff + jitter, transient provider errors) then DB | Calls the `FactExtractor`. A second attempt sends the invalid fact IDs back as feedback. |
| `validate_evidence` | DB | Verifies every citation (§4). At most one re-extraction (`MAX_REEXTRACTIONS = 1`). |
| `evaluate_requirements` | DB | Runs the deterministic rule engine. |
| `persist_findings` | DB | Writes the immutable original findings; run becomes `awaiting_review`. |
| `await_review` | none | `interrupt()` is its first statement, never inside `try/except`. |
| `finalize_report` | 3×, `OperationalError` or `OSError` | Renders and stores both report snapshots, completes the run. |
| `terminate_run` | DB | Shared terminal node for failures and cancellation. |

Every node is idempotent, because LangGraph guarantees only at-least-once execution. Nodes are thin: each calls one service function. Detail: [plan §5.1–§5.4](TECHNICAL_PLAN.md#51-the-graph).

---

## 4. "The LLM reads, Python judges"

This is the core safety boundary.

| The LLM (or demo fixtures) may… | Python always… |
|---|---|
| Return structured facts, each with a segment ID and a verbatim quote | Checks the segment belongs to a document in **this run's manifest** |
| | Locates the quote in the segment text and **computes the character offsets** itself |
| | Applies literal-value guards: a duration, date or side the quote does not state is dropped, so a value is never inferred |
| | Evaluates requirements with the rule engine in `domain/rules.py` |

The model never decides a requirement status, never produces offsets, and never sees the policy rules. Document text is treated as untrusted data: the model has no tools, the policy lives in the database, and any claim it makes must survive citation checks.

- **Evidence validator** (`evidence/validate.py`): rejects invalid citations; the graph allows one re-extraction with feedback; anything still invalid is dropped and disclosed. [Plan §5.6](TECHNICAL_PLAN.md#56-evidence-validation-algorithm).
- **Rule engine** (`domain/rules.py`): a typed policy tree (Pydantic, no `eval`, no expression strings) with fixed ALL/ANY precedence. Uncertainty stays explicit: unknown stays `unknown`, ambiguous dates never pass thresholds, unreadable documents turn gaps into `needs_review`. [Plan §5.7](TECHNICAL_PLAN.md#57-rule-evaluation-semantics), [ADR 0006](adr/0006-deterministic-rule-engine.md).

---

## 5. Data integrity

### Isolation: composite foreign keys

"No cross-case links" is a property of the schema, not a coding convention. Even a buggy query cannot create one.

| Constraint | Prevents |
|---|---|
| `run_documents(run_id, case_id) → analysis_runs(id, case_id)` and `run_documents(document_id, case_id) → documents(id, case_id)` | A run's manifest containing another case's document |
| `extracted_facts(run_id, document_id) → run_documents(run_id, document_id)` | A fact citing a document outside its run's manifest |
| `extracted_facts(segment_id, document_id) → document_segments(id, document_id)` | A fact citing a segment of a different document |
| `findings(run_id, policy_version_id) → analysis_runs` and `findings(requirement_id, policy_version_id) → policy_requirements` | A finding for a requirement of another policy version |
| `finding_evidence(fact_id, run_id)` and `finding_evidence(finding_id, run_id)` | Evidence links that cross runs |
| `review_actions(finding_id, run_id) → findings(id, run_id)` | A review targeting a finding of another run |
| `policy_requirements(parent_id, policy_version_id)` | A requirement tree spanning policy versions |

### Immutability and append-only history

Enforced by database triggers. The reusable `forbid_mutation()` function raises an `IMMUTABLE` error on any `UPDATE` or `DELETE`.

| Migration | Table | Rule |
|---|---|---|
| 0001 | `document_segments` | Never updated or deleted (`forbid_mutation`) |
| 0001 | `policy_versions` | Frozen once `confirmed` (`guard_confirmed_policy_version`) |
| 0001 | `policy_requirements` | No insert, update or delete under a confirmed version (`guard_confirmed_policy_requirements`) |
| 0002 | `run_documents`, `findings`, `finding_evidence` | Never updated or deleted (`forbid_mutation`) |
| 0002 | `analysis_runs` | Identity columns (case, policy version, snapshot, thread, mode, pipeline version, config hash) never change; runs are never deleted. Status and timestamps may move (`guard_analysis_run_identity`) |
| 0002 | `extracted_facts` | Updatable only while `pending` validation; never deleted (`guard_validated_fact`) |
| 0003 | `review_actions` | Append-only (`forbid_mutation`); unique `event_key` and `seq` |
| 0003 | `report_snapshots` | Never updated or deleted (`forbid_mutation`) |

New evidence means a new run. Reviews never change original findings; the effective status is derived from the findings plus review actions up to a cutoff `seq`. Report files contain only immutable fields, so regenerating a report at its recorded cutoff reproduces its SHA-256 ([ADR 0010](adr/0010-reproducible-report-hashes.md)). Detail: [plan §4.4](TECHNICAL_PLAN.md#44-isolation-invariants-enforced-by-the-database), [§4.5](TECHNICAL_PLAN.md#45-immutability-and-append-only-enforcement).

---

## 6. Durability

### Job queue on Postgres

`workflow_jobs` with actions `start`, `resume`, `recover` (`services/jobs.py`):

- **Claim:** `FOR UPDATE SKIP LOCKED`, so concurrent workers never receive the same job. A claim is a **lease** (`lease_owner`, `lease_expires_at`, default 600 s).
- **Crash:** when a worker dies, its lease expires and another worker re-claims the job with `attempts + 1`. Past `max_attempts`, the run fails with `RECOVERY_EXHAUSTED`.
- **Fencing:** complete, fail and extend-lease only succeed for the current lease owner of a still-running job, so a worker that lost its lease cannot overwrite the new owner's outcome.
- **Uniqueness:** a partial unique index allows one active (`queued`/`running`) job per run, and another allows one active (`queued`/`running`/`finalizing`) run per case. `idempotency_key` is unique, so a repeated start or resume request returns the same job.

### Checkpoints and resume guards

The worker uses a synchronous `PostgresSaver` (`autocommit=True`, `row_factory=dict_row`, `search_path=langgraph`) and invokes with `durability="sync"` and `version="v2"`.

The M4 spike (LangGraph 1.3.4, checkpoint-postgres 3.3.0) found behaviour the docs don't define, so the worker guards against it:

| Spike finding | Guard in `worker/main.py` |
|---|---|
| `.setup()` is safe to repeat in sequence, not concurrently | Run under a Postgres advisory lock |
| Resuming a finished thread is a silent no-op | Resume only a run whose status is `awaiting_review` |
| Resuming an unknown thread silently starts a new run | …and whose checkpoint `next` is exactly `("await_review",)` |
| `invoke(None)` after a crash re-runs only the failed node | Used to continue a crashed start or a half-finished resume |

Before any continuation, the checkpoint's `pipeline_version` and `policy_config_hash` must equal the run's, otherwise `CHECKPOINT_INCOMPATIBLE`. Detail: [plan §4.8](TECHNICAL_PLAN.md#48-keeping-application-data-separate-from-langgraph-checkpoints), [§5.9](TECHNICAL_PLAN.md#59-checkpointing-and-durability), [§5.10](TECHNICAL_PLAN.md#510-human-review-interruption-and-resumption), [ADR 0009](adr/0009-langgraph-checkpointer-and-resume-guards.md).

---

## 7. Failure handling

Two families of stable codes:

**API errors** (`errors.py`, `AppError`): the body is `{"error": {"code", "message", "details"}}`, never document text or a stack trace.

| Code | HTTP |
|---|---|
| `not_found` | 404 |
| `conflict`, `run_conflict`, `policy_unconfirmed` | 409 |
| `validation_error`, `scope_unsupported` | 422 |
| `database_unavailable` | 503 |
| `internal_error` | 500 (sanitized) |

**Per-file upload outcomes** (`DocumentErrorCode`): `FILE_UNSUPPORTED`, `FILE_ENCRYPTED`, `FILE_CORRUPT`, `FILE_IMAGE_ONLY`, `FILE_EMPTY`, `LIMIT_EXCEEDED`; a duplicate (same SHA-256 in the case) returns the existing document.

**Run errors** (`RunErrorCode`, stored on the failed run with its stage):

| Code | Cause |
|---|---|
| `SCOPE_UNSUPPORTED`, `POLICY_UNCONFIRMED`, `LIMIT_EXCEEDED` | Deterministic; no retry, routed to `terminate_run` |
| `NO_READABLE_DOCUMENTS` | Every document in the manifest is unreadable |
| `DEMO_UNSUPPORTED` | Demo mode on a packet without fixture facts |
| `PROVIDER_UNAVAILABLE` | Provider still failing after SDK retries × node retries (≤ 6 HTTP attempts); checkpoint kept |
| `PROVIDER_REFUSED`, `EXTRACTION_INVALID` | Refusal, or output that does not match the schema |
| `CHECKPOINT_INCOMPATIBLE`, `RESUME_INCOMPATIBLE` | Resume/recover guards (§6) |
| `RECOVERY_EXHAUSTED` | Job re-claimed more than `max_attempts` times |
| `INTERNAL` | Anything unexpected; only the exception type is logged |

Logs carry IDs, hashes, counts and codes only. Detail: [plan §3.5](TECHNICAL_PLAN.md#35-error-handling-model), [§5.8](TECHNICAL_PLAN.md#58-retry-behavior), [§5.11](TECHNICAL_PLAN.md#511-prd-failure-scenarios-and-the-mechanism-for-each).

> The plan's §3.5 proposes RFC 9457 problem-details bodies and a mapped `IMMUTABLE_RECORD` code; as built, the API uses the simpler `{"error": {...}}` envelope above.

---

## 8. Layering rules

```mermaid
flowchart TD
    api[api/ routes] --> services
    graph[graph/ nodes] --> services
    worker --> graph
    services --> db[db/ models]
    services --> documents & evidence & llm & reports
    documents --> domain
    evidence --> domain
    llm --> domain
    eval --> domain & evidence & llm
    web[web/] -. HTTP only .-> api
```

- `domain/` is pure: no I/O, no database.
- `documents/`, `evidence/`, `llm/` depend only on `domain/` (plus `config` for the LLM factory).
- `services/` own transactions; `api/` routes and `graph/` nodes stay thin and call services.
- `web/` talks to the API over HTTP only; it never touches the database.
- `eval/` reuses the pure functions without a database.

See [plan §6](TECHNICAL_PLAN.md#6-project-structure) for the full tree.
