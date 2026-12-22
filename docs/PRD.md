# Prior Authorization Documentation Intelligence

**Product Requirements Document**

> Converted from `Prior_Authorization_PRD.docx` (v1.0) on 2026-12-17 so that tools and future sessions can read it. Only the formatting changed; the wording is the original's. If the two ever disagree, the .docx is the source of truth until we retire it.

Version: 1.0 | Date: December 17, 2026 | Status: Proposed MVP specification

Intended audience: Product owner, AI engineer, backend developer and reviewers of the portfolio application.

## 1 Problem and opportunity

When a physician orders a medical service that requires prior authorization, the provider must prepare a request that addresses the applicable payer's requirements. The information needed may be spread across referrals, progress notes, treatment records and imaging reports. Authorization coordinators must interpret the requirements, locate relevant documentation, reconcile conflicting statements and obtain clarification. Incomplete packets and evidence that is difficult to find can create additional work and delays.

The target problem is the manual effort and error risk involved in assembling and verifying supporting documentation before submission. A second, later use case is resolving a payer's request for additional information or stated denial reason by checking whether supporting evidence already exists.

The proposed product helps a coordinator compare a versioned set of policy requirements against available records, locate and verify evidence, and resolve gaps through human review. It produces an inspectable documentation assessment and report. The insurer continues to make the authorization decision; physicians retain responsibility for clinical judgments.

### Evidence that the problem matters

| Finding | Interpretation for the product |
| --- | --- |
| Nearly 53 million Medicare Advantage requests in 2024; 4.1 million were fully or partly denied (7.7%). [1] | Large, recurring workflow. The aggregate figures do not identify preventable documentation-related denials. |
| In the 2025 AMA survey, physician practices reported about 40 requests per physician each week and 13 hours of physician and staff effort. [2] | Reduce a measurable portion of administrative review work. These are survey estimates for the whole authorization process. |
| A 2022 HHS OIG investigation found that an estimated 13% of denied requests met Medicare coverage rules. Some cases cited insufficient records despite reviewers finding adequate evidence. [3] | Surface overlooked evidence as well as missing items; preserve the source and context of every finding. |
| A 2025 radiation oncology quality improvement study of 6,551 cases found a 65.4% relative decline in denials and 33.9% shorter median authorization time associated with integrated software. [4] | A workflow-oriented product is plausible; the study used rule-based software in a different specialty and does not prove our AI approach works. |

### Product hypothesis

If an authorization coordinator can see a reliable requirement checklist with precise citations, uncertainty and a clear follow-up action, the coordinator can review case documentation more quickly while maintaining or improving accuracy. Validate the hypothesis with timed synthetic tasks, labeled cases and a future practitioner review. Do not claim improved denial rates or patient outcomes without appropriate prospective evidence.

## 2 Domain context and market

### Where the product fits

1. A clinician orders a service.

2. The provider or payer confirms whether prior authorization is required and supplies applicable requirements.

3. The coordinator gathers the required information and supporting records.

4. The coordinator uses this product to verify documentation and resolve issues.

5. The provider submits the request using its established process.

6. The payer approves, denies or requests more information.

7. If additional information is requested, the coordinator can prepare supplemental evidence; this is a later release.

The initial application occupies step 4 and exports an internal review packet for step 5. It does not make member-specific coverage determinations, submit to the payer or receive live payer decisions.

### Regulatory and interoperability relevance

Under CMS-0057-F, affected payers must provide specific reasons for certain denials beginning in 2026. The rule also sets maximum response periods of 72 hours for expedited requests and seven calendar days for standard requests for certain affected payers, with stated exceptions. Prior Authorization APIs for affected payers are scheduled for implementation beginning in 2027. These provisions apply to medical items and services under the rule rather than drug authorizations; requirements differ by payer and program. [5]

HL7 Da Vinci provides three relevant implementation guides: Coverage Requirements Discovery (CRD), Documentation Templates and Rules (DTR), and Prior Authorization Support (PAS). DTR is the closest architectural analogue: it guides collection and review of information against documentation requirements. [6] The MVP is DTR-inspired and does not claim FHIR conformance or regulatory compliance.

A 2026 systematic review of AI in prior authorization reported limited operational validation, generalizability and equity evidence. [7] Our evaluation should explicitly measure evidence correctness and failure modes.

### Competitive landscape

| Product or standard | Publicly described capabilities |
| --- | --- |
| Cohere Health | Extracts clinical information, prepopulates forms, guides evidence collection and integrates with authorization workflows. [8] |
| Waystar | Requirement verification, supporting attachments, submission automation and status management. [9] |
| HL7 Da Vinci DTR | Computable payer documentation requirements and structured information collection. [6] |

Existing products validate the workflow category, but demonstrate competitive overlap. This project is an independently designed portfolio prototype, not a claim of novel market capability. Its differentiators for demonstration are transparent evidence provenance, reproducible evaluation, conservative handling of missing or conflicting facts, versioned rules and durable review workflows.

### Product discovery still required

Before a real deployment, interview authorization coordinators and a clinical reviewer to confirm the highest-effort steps, common missing evidence, document formats, expected terminology, and how often new records are actually required. Observe a consented, appropriately governed workflow and validate the proposed interaction without introducing real patient data into this prototype.

## 3 Target users and product scope

### User roles and jobs

| Role | Primary job | MVP interaction |
| --- | --- | --- |
| Authorization coordinator | Prepare a complete, traceable documentation packet. | Create case; attach records; inspect findings; request clarification; export a report. |
| Reviewer | Verify claims and resolve ambiguity. | Confirm or override findings with a recorded reason; mark items for follow-up. |
| Policy maintainer | Ensure requirements reflect the selected source and scope. | Inspect and confirm a proposed configuration; version changes. |

In the local MVP these are logical roles represented by a single explicit demo reviewer identity. Production authentication, authorization, separation of duties and organizational tenancy are deferred. A clinician must confirm clinical interpretations outside the scope of this prototype.

### Scope decisions

| Area | MVP decision |
| --- | --- |
| Specialty and service | Outpatient knee MRI documentation. One explicitly selected pathway, one policy version per run. |
| Data | Synthetic patient cases and clearly labeled fictional reference documents only. |
| Policy | Seed a fictional demo payer policy; optionally support locally configured, reviewed mapping from a real public policy. |
| Documents | Text PDFs and UTF-8 TXT; multiple files per case; no OCR. |
| Workflow | Create case, extract facts, verify evidence, evaluate, pause for review, export, rerun after new evidence. |
| Deployment | Local Docker Compose; PostgreSQL; synthetic-only demo mode; provider adapter for real LLM calls on synthetic data. |

Aetna's Clinical Policy Bulletin 0171 is a useful research example because knee MRI criteria include alternative pathways, such as non-injury and injury-related presentations with different requirements. [10] Do not translate the whole policy into a flat checklist. A clinical bulletin alone cannot establish patient benefits, which payer rule applies or whether authorization is required. Obtain and confirm the exact intended source and pathway before using any real policy mapping.

### Non-goals

- Diagnosis, treatment recommendations, clinical decision support, medical necessity or coverage adjudication.

- Approval predictions, denial prevention guarantees or automatic insurance submissions.

- Real patient data, EHR connections, PII detection claims, production HIPAA compliance.

- Live payer APIs, eligibility checks, broad payer policy discovery, OCR or live appeals.

- Generic chatbot, autonomous agent, multi-agent orchestration or a vector database merely for demonstration.

### Priorities and release boundaries

P0 means required for the first demonstrable release. P1 means valuable after the P0 workflow and evaluation are working: additional selected branches, policy comparison, document timelines, changed-finding comparison, and denial or additional-information analysis. P2 covers external integrations and wider deployment. An unsupported feature must remain visibly out of scope, not appear to work through a simulated result.

## 4 User journey and product experience

### Primary workflow

1. Open the case list. Create a case with synthetic patient reference, planned procedure, side, date and chosen policy pathway.

2. Inspect the selected confirmed policy and its requirements. If the scope is not supported or the configuration is unconfirmed, stop analysis and explain how to correct it.

3. Upload the order, notes and supporting records; inspect extraction success or errors. Resolve invalid files where possible.

4. Start analysis. The workspace displays processing stage and status. Every run is linked to the exact input snapshot.

5. Inspect findings in a checklist. Select a requirement to see policy source, patient evidence, calculation details, conflicts and documentation questions.

6. Resolve a finding through review. Accept, override with a reason or record unresolved follow-up. If new evidence is needed, add documents and initiate a new analysis run.

7. Export the report. It shows the original machine findings, effective reviewed findings, source links and unresolved items.

### Screen requirements

| Screen | Main capabilities |
| --- | --- |
| Case list | Search by synthetic case ref; filter by processing or review state; show document count and latest run; load a sample case. |
| Create case | Required fields, supported pathway selector, policy version, synthetic-data notice; inline validation. |
| Policy inspector | Source, retrieval timestamp, policy mode, nested requirement tree, review confirmation record and version history. |
| Case workspace | Context summary, uploads, document processing states, analysis controls, checklist and evidence viewer. |
| Run history | Immutable input set, run and review statuses, timestamps, version metadata, error summaries, links to prior runs. |
| Report | Original and reviewed status, unresolved issues, source references, print-friendly HTML and JSON download. |

### Example case and output

The following example uses a fictional policy for an MRI documentation review. The simulated threshold and criteria do not represent Aetna or any real insurer's universal requirements.

| Requirement | Evidence found in synthetic records | Finding |
| --- | --- | --- |
| Persistent symptoms | Note #1 records ongoing left knee discomfort. | Supported |
| Completed treatment for at least 4 weeks | Follow-up note says exercises were undertaken but gives no dates or duration. | Insufficient |
| Treatment response recorded | No relevant assessment appears in processed documents. | Not found |
| Correct side | Order says left; supporting note discusses right knee. | Conflicting |

When a finding is selected, the reviewer sees the original source page, exact quotation, the configured policy rule, the rationale and a question such as “Is there an existing note showing the treatment period?” The app never asks a clinician to document an event that did not occur.

The UI must communicate uncertainty with words and accessible status icons; do not use color alone. Display documentation counts rather than approval likelihood or a misleading readiness percentage.

## 5 Functional requirements Case and policy

Each numbered requirement includes an implementation obligation and a verifiable acceptance criterion. P0 requirements define the MVP release gate.

### Case and document intake

| ID | Requirement and acceptance criterion |
| --- | --- |
| FR-01 P0 | Create a case with synthetic patient ref, procedure, laterality, request date, selected pathway and policy version. Reject invalid enums and missing required fields; unsupported scope is clearly identified. |
| FR-02 P0 | List and inspect cases, documents and run status. A newly created case is visible and the latest run and unresolved counts agree with persisted data. |
| FR-03 P0 | Accept multiple PDFs/TXT files with type, size and count limits; safe generated storage names and SHA-256 hash. Unsupported, encrypted or corrupt files produce actionable errors; duplicate file hash within a case is rejected or identified without duplicate segments. |
| FR-04 P0 | Extract canonical text with stable page or section identifiers and offsets. An image-only or empty file produces a visible processing issue. Source references resolve to the original document/segment, without fabricated OCR. |
| FR-05 P1 | Infer document type and explicit document date and identify inconsistent synthetic case identifiers. Unknown classifications and dates remain unknown; a conflicting identifier requires manual review. |

### Policy intelligence

| ID | Requirement and acceptance criterion |
| --- | --- |
| FR-06 P0 | Store a versioned policy snapshot with payer, identifier, source locator, retrieval date, content/config hashes and optional effective date. Demo policy has a fictional payer; unavailable effective date remains null. |
| FR-07 P0 | Seed a structured, human-reviewed requirement tree with leaf predicates, ALL/ANY groups and applicability conditions. The inspector shows original source references and the selected pathway; unconfirmed configurations cannot be analyzed. |
| FR-08 P0 | Validate permissible rule operators and input types. Reject cycles, invalid references, unsupported operations and invalid group structure. No dynamic execution of arbitrary policy expressions. |
| FR-09 P0 | Handle additional, irrelevant or unsupported pathways without treating them as unmet requirements. An unknown applicability condition produces needs_review; requirements outside a confirmed inapplicable branch are not_applicable. |
| FR-10 P1 | Allow a maintainer to propose AI-extracted rules and compare versions with a human confirmation step. Confirmed versions are immutable; revised mappings require a new version. |

### Policy implementation constraints

Use a declarative validated rule schema, not freeform executable code. Preserve source location, scope, explicit AND/OR structure and known predicates. For real sources, retain policy snapshots locally only where permitted and do not redistribute a third-party policy without a reuse basis. Version identity must include the confirmed configuration hash, not only the URL. No live policy scraping is required for P0.

## 6 Functional requirements Evidence and decisions

### Extraction and verification

| ID | Requirement and acceptance criterion |
| --- | --- |
| FR-11 P0 | Extract relevant structured facts using a provider adapter and Pydantic schema; facts include type, value, dates, laterality, negation, temporal state, exact quote and source location. Unspecified values remain unknown. |
| FR-12 P0 | Process the complete bounded case packet, segmenting longer inputs. The manifest records success or failure per document. An omitted or unreadable relevant source cannot silently result in not_found. |
| FR-13 P0 | Validate source ID, document membership, case membership, quote and offsets. Invalid references are rejected or flagged; no finding can cite an unrelated document, including one from another case. |
| FR-14 P0 | Distinguish planned, completed, ongoing and historical events; negated symptoms do not become positive evidence. Dates or treatment durations are never inferred merely from elapsed days between two notes. |
| FR-15 P1 | Build a timeline of explicitly dated events; label undated and ambiguous events. A date range may be used only if its meaning is supported by the source. |

### Evidence assessment and resolution

| ID | Requirement and acceptance criterion |
| --- | --- |
| FR-16 P0 | Evaluate each applicable requirement using validated source facts and the rule schema. Use Python for numeric, date, laterality and Boolean checks; preserve operands and results. |
| FR-17 P0 | Detect missing, insufficient and conflicting documentation. A contradictory item remains conflicting or requires review until resolved; an ambiguous date does not pass a numeric threshold. |
| FR-18 P0 | Present a concise explanation, relevant evidence links, and a documentation clarification question when appropriate. Supported findings require semantically relevant source evidence. |
| FR-19 P0 | Preserve uncertainty and coverage of the processed packet. If a document needed for an assessment could not be read, mark affected requirements needs_review and disclose processing failure. |
| FR-20 P1 | Compare original and supplemented runs; show which requirements changed, which evidence was added and what remains unresolved. Do not carry reviewed overrides automatically. |

### Evidence status semantics

| Status | Meaning |
| --- | --- |
| supported | Validated documentation supports the configured requirement. |
| insufficient | Related evidence exists but does not establish every required element. |
| not_found | No supporting evidence found in a sufficiently processed packet; does not establish that an event did not happen. |
| conflicting | Relevant records contain a material unresolved inconsistency. |
| needs_review | Scope, meaning, dates, incomplete processing or uncertainty prevents a reliable assessment. |
| not_applicable | Confirmed inactive branch or condition. Unknown applicability must not be assigned this status. |

A quote that matches a source proves textual provenance only. Its relevance and meaning require semantic validation and evaluation. Assessment statements should report what the records document and should not replace clinical judgment.

## 7 Functional requirements Review and reports

### Human review and lifecycle

| ID | Requirement and acceptance criterion |
| --- | --- |
| FR-21 P0 | Persist the original findings, then pause for a review decision. A reviewer can confirm, override or mark follow-up; an override requires a reason. Original machine findings remain intact. |
| FR-22 P0 | Record reviewer actions as append-only events tied to finding, run and reviewer identity. Reviewed status is derived from the applicable latest actions; original status remains accessible. |
| FR-23 P0 | Reanalysis creates a new run referencing a new immutable input manifest. Additions to the case never change earlier run inputs or original findings. Prior reviews remain history. |
| FR-24 P0 | Implement graph pause/resume on the same run thread. Restarting the worker while awaiting review retains the pending review. A duplicate review event or resume command cannot duplicate persisted actions or exports. |
| FR-25 P0 | Allow a reviewer to finish a reviewed documentation report even if some items remain unresolved, with the unresolved item list clearly shown. No implied payer acceptance. |

### Reporting and observability

| ID | Requirement and acceptance criterion |
| --- | --- |
| FR-26 P0 | Export JSON and print-friendly HTML with case ref, policy version/mode, document input IDs, completeness, source quotes, original findings, reviewed findings, questions, reviewer event cutoff, model and pipeline metadata. |
| FR-27 P0 | Preserve a reproducible report snapshot. An earlier report can be regenerated as of its recorded review cutoff, even after subsequent actions. Retain report metadata and content hash. |
| FR-28 P0 | Show processing states and stage changes, failures, timestamps and retry outcome. Capture token usage, durations and actual provider/model identifier where available. |
| FR-29 P1 | Summarize recurring gap categories and review corrections across synthetic cases. Denominators and sample size are visible; no claim of clinical improvement. |

### Follow-up denial and information requests

| ID | Requirement and acceptance criterion |
| --- | --- |
| FR-30 P1 | Upload a synthetic payer response, extract its stated reason and source location, and distinguish additional-info request from denial. Unknown meaning requires reviewer input. |
| FR-31 P1 | Match reason to configured requirements and original or supplemental evidence. Surface existing evidence or missing documentation with exact citations and a review checklist. |
| FR-32 P2 | Integrate real payer exchanges, scheduling/status management, and formal appeal workflows only after appropriate access, validation and privacy controls. |

The denial analysis is an expansion of the core evidence matching problem. Reuse the same policy configuration and verified fact extraction instead of creating a separate unconstrained agent.

## 8 Proposed system architecture

The backend is the authoritative service for application state. The frontend calls HTTP endpoints and does not manipulate the database. Model interpretation, deterministic assessment and human review have independent responsibilities.

| Layer | Proposed implementation |
| --- | --- |
| User interface | Streamlit case workspace and reports, calling FastAPI. *Superseded by ADR 0013: React frontend in `web/`.* |
| API | FastAPI routes, Pydantic request/response schemas, service layer and consistent error handling. |
| Data | PostgreSQL, SQLAlchemy and Alembic; local storage abstraction for files. |
| Document processing | PyMuPDF and UTF-8 parsing with segment-level provenance. |
| Model integration | Lightweight LangChain model adapter and structured outputs, one configurable provider, versioned prompts. |
| Orchestration | LangGraph StateGraph, explicit routing and interrupt/resume; PostgreSQL checkpointer. |
| Execution | Single local worker claims queued/resume jobs atomically; durable graph state for recovery. |
| Evaluation | pytest, fixture dataset, baseline and pipeline comparison scripts; optional LangSmith tracing for synthetic data only. |

### Graph nodes and routing

| Node | Responsibility and next action |
| --- | --- |
| validate_case | Validate input manifest and confirmed policy; exit with an explicit error or continue. |
| extract_documents | Reuse successfully processed immutable segments; track per-file issues. |
| extract_facts | Run structured LLM extraction; return fact IDs or bounded recoverable errors. |
| validate_evidence | Verify structure, quotes, offsets and case membership; route recoverable failure to bounded retry; mark unresolved when exhausted. |
| evaluate_requirements | Run deterministic rules; interpret evidence and record statuses plus relevant fact IDs. |
| persist_findings | Atomically persist original findings and completeness; commit before review. |
| await_review | Invoke interrupt to pause with references to pending findings; resume on validated review action. |
| finalize_report | Derive reviewed state; generate/persist report snapshot; end the graph. |

If supplemental documents arrive, retain the existing run and create a new run with a new thread ID. Review overrides resume the original run only for its unchanged inputs.

### State and durability design

Graph state stores run ID, case ID, policy version/hash, manifest IDs, stage, fact/finding IDs and bounded retry/error metadata. Avoid duplicating full clinical documents in checkpoints. Graph checkpoints represent execution state; application tables remain the canonical source for documents, facts, findings and audit events.

Use one thread ID per analysis run. Nodes with database or file side effects must be idempotent; an interrupted node can execute again on resumption. Put the interrupt in its own node, with no prior non-idempotent write. Enforce single active execution per run with atomic job claiming and idempotency keys. A checkpointer does not replace the worker queue, application transactions or audit tables. [11]

## 9 Data model

Use UUID primary keys, UTC timezone-aware timestamps, foreign keys and controlled status enums. Store flexible rule parameters and extraction payloads in JSONB; keep key identities, relationships and statuses as typed columns. All original uploads are stored behind a local storage interface.

| Entity | Key fields and constraints |
| --- | --- |
| cases | id; synthetic_patient_ref; procedure; laterality; request_date; policy_version_id; selected_pathway; timestamps. Case may receive new documents over time. |
| policy_versions | id; payer; policy_number; mode; source_url; retrieved_at; effective_date nullable; snapshot_storage_key nullable; source_hash; config_hash; scope; review_status; reviewer_ref; reviewed_at. Confirmed version immutable. |
| policy_requirements | id; policy_version_id; parent_id; key; node_type; description; rule_config JSONB; source_locator; order. Unique key per version. |
| documents | id; case_id; original_filename; storage_key; sha256; media_type; document_date nullable; processing_status; error code; created_at. Unique case_id and sha256. |
| document_segments | id; document_id; page_number or section; ordinal; canonical_text; offsets; text_hash. Unique stable segment identity. |
| analysis_runs | id; case_id; policy_version_id; selected_pathway; case snapshot; thread_id; status; review_status; stage; execution_mode; model_id; prompt_version; pipeline_version; config_hash; timestamps; usage; completeness; error metadata. |
| run_documents | run_id; document_id; recorded content hashes and extraction version. Immutable input manifest. |
| extracted_facts | id; run_id; segment_id; fact_type; value JSONB; event_date/end nullable; laterality; negated; temporal_state; quote; offsets; validation_status; ambiguity. |
| findings | id; run_id; requirement_id; status; explanation; clarification_question; calculation_details; created_at. Unique run/requirement pair. |
| finding_evidence | finding_id; fact_id; relationship (supports, contradicts, contextual). Both references must belong to same run. |
| review_actions | id; finding_id; reviewer_ref; action; new_status nullable; reason; event_key unique; created_at. Append-only. |
| report_snapshots | id; run_id; review_cutoff or event sequence; content_hash; format; storage_key; created_at. Immutable report content. |
| workflow_jobs | id; run_id; action (start/resume/recover); status; attempt count; lease/heartbeat; idempotency_key; timestamps. Atomic job claim. |

### Relationship invariants

One case has many documents and runs; one run has one manifest, one policy version and many facts and findings. Findings point to a requirement in the same policy and evidence within the same run. Review events never replace original findings. Foreign keys and service checks reject references across cases. Graph checkpointer tables managed by the LangGraph persistence adapter are separate from the domain schema.

## 10 API contracts and state transitions

All resource references are checked for existence and compatible case/run association. Use documented response models, structured error codes and HTTP status semantics. API examples omit deployment authentication because MVP is local and synthetic only.

| Method and route | Purpose |
| --- | --- |
| POST /cases | Create validated case; return case ID and scope status. |
| GET /cases | Paginated case list and latest-run summary. |
| GET /cases/{case_id} | Case detail and selected policy version. |
| POST /cases/{case_id}/documents | Multipart upload; return per-file outcomes. |
| GET /cases/{case_id}/documents | Document metadata, extraction status and errors. |
| GET /documents/{document_id}/segments | Source text and stable location metadata for inspection. |
| GET /policy-versions | List available policy snapshots and modes. |
| GET /policy-versions/{version_id} | Inspect nested requirements, scope and review status. |
| POST /policy-versions/{version_id}/review | Confirm proposed configuration; reject mutation of a confirmed version. |
| POST /cases/{case_id}/runs | Snapshot exact inputs and metadata; enqueue start job; return run ID and status (202). |
| GET /cases/{case_id}/runs | List historical runs. |
| GET /runs/{run_id} | Poll stage, completeness, original findings, review status and actions. |
| POST /findings/{finding_id}/reviews | Validate and append an idempotent human review event. |
| POST /runs/{run_id}/resume | Validate review completion/intent; enqueue a resume command for the same thread. |
| GET /runs/{run_id}/report | Request original or reviewed report with format and snapshot/cutoff; expose unresolved issues. |
| GET /health | API health plus dependency readiness without exposing credentials. |

### Run status and review status

Execution status: queued → running → awaiting_review → finalizing → completed; failed and cancelled are explicit terminal states. A bounded failure with sufficient partial evidence may reach awaiting_review only with incomplete coverage prominently disclosed. Recovery of interrupted execution is allowed only when the stored graph state and manifest versions remain compatible.

Review status is independent of evidence status: unreviewed, in_progress, reviewed_with_open_items, or reviewed. A reviewed report may contain unresolved documentation questions; reviewed does not mean authorized. Starting a new analysis is always a new run.

Use conflict responses for duplicate execution, unconfirmed policies or incompatible resume attempts; validation responses for malformed inputs; not-found for unavailable resources. Avoid returning raw provider errors, credentials or source text in ordinary logs.

## 11 Nonfunctional requirements and reliability

### Product constraints

| Category | MVP requirement |
| --- | --- |
| Bounded inputs | Proposed defaults: 10 files per case, 10 MB/file, 50 total PDF pages and 60,000 extracted characters per run; configurable. Reject or explicitly require scope reduction beyond limits; never silently truncate. |
| Reliability | Bounded retries for transient provider errors, timeouts, malformed output handling, per-stage error code, recovery or explicit terminal failure. No infinite retry loops. |
| Auditability | Record exact policy, input hashes, model, prompt, pipeline version, original findings and reviewer events. A report is reproducible from stored findings; model re-execution may differ. |
| Latency | Proposed demo target: most supported small synthetic packets finish analysis within 90 seconds, excluding time awaiting review. Measure actual p50/p95 and failures; no claimed SLA. |
| Accessibility | Readable text, explicit labels, keyboard-friendly controls, status via text and icons, no color-only meaning. |
| Reproducibility | Pinned compatible dependencies, migration command, seed fixtures, documented startup and evaluation commands. |
| Data boundaries | Synthetic-only MVP, localhost binding, input size limits, safe file handling, no secrets committed and no raw medical texts in ordinary logs. |

Real electronic protected health information (ePHI) would require separate risk assessment, appropriate contractual arrangements with relevant service providers and a full security and privacy program; encryption alone does not establish compliance. [12] No actual patient records are permitted in this project, including an LLM API request or hosted trace.

### Failure scenarios and expected behavior

| Failure | Expected behavior |
| --- | --- |
| Corrupt, duplicate or image-only file | Record file outcome; no silent OCR or false absence. |
| Model outage or rate limit | Bounded retries; save recoverable state; otherwise fail with useful stage message. |
| Invalid model citation | Reject/flag, retry within configured bounds, then route to review. |
| Unsupported policy pathway | Block assessment and communicate scope limitation. |
| Worker restart | Recover from compatible checkpoint; no duplicate original findings or reviews. |
| Concurrent run claim | One worker holds the execution lease; others cannot claim active job. |
| Embedded prompt injection | Treat documents as untrusted evidence. No instructions from records may invoke tools, change policy or access outside the case. |
| Unavailable credentials | Explicit deterministic sample mode; unsupported arbitrary inputs are reported as such. |

Demo mode should use transparent rules and fixtures, and real-provider mode should use the same domain contracts. Demo output must not be reported as LLM benchmark results.

## 12 Evaluation and success criteria

A product prototype is successful only if its evidence and uncertainty handling are demonstrably reliable. Build a labeled synthetic benchmark before tuning prompts. Synthea provides synthetic histories and FHIR/CSV data [13]; supplement with handcrafted multi-document packets and independently recorded expected findings. Do not treat synthetic cases as clinical validation.

### Dataset and methodology

- Develop 5 initial cases through the full workflow; expand to about 30 packets, with 10 development and 20 held-out cases. Group related variations in the same split to avoid leakage.

- Include supported, missing, insufficient, conflicting, wrong-side, negated, planned-versus-completed, ambiguous-date, unsupported-pathway, unreadable-file and injection scenarios.

- For each case, label intended scope, expected status for each requirement, acceptable source spans, relevant conflicts and required clarification. Use a written adjudication guide; a second reviewer is desirable.

- Compare keyword/rule matching, a single prompt with the same model and source packet, and the structured pipeline on identical held-out cases. Use the same model/version and clearly record execution mode, inclusion/exclusion and failures.

- Report per-status metrics plus errors. Do not tune against held-out examples, fabricate numbers or omit cases that failed processing.

### Prototype metrics and proposed gates

| Metric | Measurement and target |
| --- | --- |
| Supported precision | Correct supported predictions ÷ all supported predictions; proposed target ≥ 95%. Include denominator and false-positive cases. |
| Gap recall | Correctly flagged reference gaps ÷ all reference gaps (insufficient/not_found), with uncertainty routing reported separately; proposed ≥ 90%. |
| Status macro F1 | Average across statuses represented in the reference set; proposed ≥ 0.80. Report per-status support and unrepresented labels. |
| Citation validity | Mechanically valid document/segment/quote/offset links ÷ all cited links; 100% for emitted evidence links. |
| Evidence semantic support | Findings with sufficiently relevant labeled or reviewed supporting spans ÷ evidence-backed findings assessed; proposed ≥ 90%. |
| Processing and isolation | Zero cross-case links; zero fabricated citations emitted; invalid source failures visible; report failure rate separately. |
| Review time | Compare manual versus assisted review on matched synthetic tasks with order counterbalanced; proposed 25% median reduction, with accuracy tracked. |
| Cost and latency | Report run durations, token consumption and cost only when configured pricing is available; no claim before measurement. |

Targets are proposed engineering goals, not achieved performance or proof of safety. Small sample sizes make results uncertain; report raw counts and limitations. If targets are missed, report failures and narrow the scope or revise the implementation, rather than presenting unsupported success.

## 13 Implementation roadmap and release gate

The roadmap is ordered to fit a solo portfolio build. Estimated 35–50 focused hours over roughly 4–6 weeks at 1–2 hours per day; model setup and evaluation may require additional time. Deliver a complete vertical slice before adding P1 features.

| Milestone | Deliverable and exit test |
| --- | --- |
| M1 Scope and data (4–6h) | Fictional confirmed policy schema, five realistic synthetic packets and expected statuses. Reviewer can explain each result manually. |
| M2 Backend and ingestion (6–8h) | PostgreSQL migrations, case APIs, uploads, source segments. One packet extracted with exact locations. |
| M3 AI and rule engine (8–12h) | Real model adapter, demo path, Pydantic extraction, evidence verification and conditional assessment; one case produces persistent findings. |
| M4 Durable orchestration (5–7h) | LangGraph with Postgres checkpointing and worker jobs. Demonstrate restart while paused, bounded retry, idempotent resume and same-run checks. |
| M5 Interface and reports (6–8h) | Case dashboard, evidence detail, review, history, supplemental files and export. Demonstrate end-to-end sample workflow. |
| M6 Evaluation and delivery (6–9h) | Held-out labels, baselines, evaluation scripts, tests, measurements and documented limitations; reproducible setup and demo video. |

### Required tests

- Policy tree ALL/ANY semantics, unknown applicability, unsupported scope.

- Source offsets and quotation validation, rejection of cross-case evidence.

- Negation, temporal state, laterality, missing date and explicit duration calculations.

- Duplicate/corrupt/image-only uploads and prompt injection in documents.

- Domain constraints, atomic job claims, immutable run manifests and append-only review events.

- Restart at human interrupt, duplicate resume and replay safety, provider failures, bounded retry.

- Complete API workflow using mock provider; PostgreSQL integration checks; no paid API calls in unit tests.

### Definition of done

The stack starts via documented Docker Compose commands and migrations; seeded cases run without credentials in labeled demo mode. The model adapter is implemented, and real-provider verification status is accurately reported. A confirmed policy yields actual source-linked findings. Missing, conflicting and unreadable inputs have distinct outcomes. Review pauses/resumes, corrective events are retained and new documents produce a new run. Exports include unresolved findings. Critical tests pass. The evaluation command reproduces actual measured results or explicitly marks provider runs not performed.

### GitHub deliverables

Include README (problem, user, demo, setup, limitations), architecture and policy scope documentation, API schema, migrations, fixtures, tests, evaluation scripts and results, plus a short demo showing one gap, one conflict, one human correction and an additional-document run.

## 14 Open decisions and release roadmap

### Decisions to settle early

| Decision | Proposed default and consequence |
| --- | --- |
| Policy and pathway | Fictional knee MRI policy, one bounded pathway. Optional confirmed real mapping may follow. This provides a reliable, legally shareable demo. |
| Model provider | Use one supported provider via a small LangChain adapter, configured by environment; keep demo path independent. Actual provider calls depend on available credentials. |
| Frontend | Streamlit for first release; change only if usability or existing repository requirements justify it. *Superseded by ADR 0013: React frontend in `web/`.* |
| Review scope | Confirm/correct findings and finish report even with unresolved items; no clinical adjudication. |
| Input completeness | Process all bounded text segments instead of top-k retrieval. Introduce retrieval only after demonstrating acceptable evidence recall. |
| User validation | Interview an authorization coordinator before claiming real operational value. Clinical and policy expertise required for actual use. |

### Risks and controls

| Risk | Mitigation |
| --- | --- |
| Incorrect policy mapping | Human-reviewed, versioned scope; source locators and testable Boolean structure; stop on unconfirmed scope. |
| Hallucinated or misinterpreted evidence | Structured facts, validated source spans, deterministic rules and review; measure semantic accuracy separately from quote validity. |
| Wrong patient or contradictory facts | Case isolation, explicit synthetic references, laterality and date validation; surface unresolved conflicts. |
| Automation bias | Original versus reviewed findings, uncertainty labels, no approval or denial predictions. |
| Excessive complexity | Start with one procedure and pathway; use explicit graph nodes and a single worker; no autonomous agents or vector index. |
| Benchmark leakage | Group related variants, freeze held-out labels and report all outcomes. |
| Sensitive data exposure | Synthetic inputs only, local storage and traces, no raw texts in normal logs. |
| Changes in regulations or policies | Keep source dates, versions and effective dates when known; future real integrations require fresh review. |

### P1 and P2 roadmap

P1 expands the product within the same problem: second policy branch, policy version comparison, documented timelines, review history comparison, synthetic denial/additional-information reason extraction and source-linked evidence response. Prioritize denial analysis after P0 rather than expanding every capability.

P2 introduces longer documents and measured hybrid retrieval, OCR, FHIR and DTR-compatible questionnaires, CRD/PAS interoperability, real payer integration, authenticated organizational access and production operational/security validation. None is a requirement for the first portfolio release.

### Portfolio story

Explain the verified problem, the chosen narrow scope, how rule evaluation and model interpretation are separated, why workflow checkpoints and human review are useful, and the measured comparison with simpler baselines. Describe actual outcomes from your evaluation; do not substitute industry statistics for your own project results.

## 15 Research references

Research reviewed through December 17, 2026. These sources support the problem framing and design decisions; they do not validate this prototype. The proposed workflow, targets, timeline and rules schema are product design decisions.

[1] KFF. Medicare Advantage Insurers Made Nearly 53 Million Prior Authorization Determinations in 2024. 2026. https://www.kff.org/medicare/medicare-advantage-insurers-made-nearly-53-million-prior-authorization-determinations-in-2024/

[2] American Medical Association. 2025 Prior Authorization Physician Survey (released May 2026). https://www.ama-assn.org/system/files/prior-authorization-survey.pdf

[3] HHS Office of Inspector General. Some Medicare Advantage Organization Denials of Prior Authorization Requests Raise Concerns About Beneficiary Access to Medically Necessary Care. April 2022; review of June 2019 denials. https://oig.hhs.gov/reports/all/2022/some-medicare-advantage-organization-denials-of-prior-authorization-requests-raise-concerns-about-beneficiary-access-to-medically-necessary-care/

[4] Chen WC et al. Integrating Prior Authorization Into Clinical Workflows for Care Access and Practitioner Experience. JAMA Network Open, December 22, 2025. https://doi.org/10.1001/jamanetworkopen.2025.49093

[5] CMS. Interoperability and Prior Authorization Final Rule CMS-0057-F; fact sheet and workflow details. https://www.cms.gov/newsroom/fact-sheets/cms-interoperability-prior-authorization-final-rule-cms-0057-f

[6] HL7 Da Vinci. Documentation Templates and Rules Implementation Guide, version 2.2.0. https://www.hl7.org/fhir/us/davinci-dtr/en/

[7] Mousavi T, Shaya FT, Cooke CE. Artificial intelligence in prior authorization and coverage decisions: A systematic review of methods, evidence gaps, and future implications for patient access. J Manag Care Spec Pharm, September 2026. https://pubmed.ncbi.nlm.nih.gov/42640127/

[8] Cohere Health. Prior Authorization Solutions for Providers (vendor-described capabilities). https://www.coherehealth.com/solutions/providers

[9] Waystar. Authorization solutions (vendor-described capabilities). https://www.waystar.com/our-platform/financial-clearance/authorizations/

[10] Aetna. Clinical Policy Bulletin 0171: Magnetic Resonance Imaging of the Extremities. https://www.aetna.com/cpb/medical/data/100_199/0171.html

[11] LangGraph documentation. Interrupts and checkpointers. https://docs.langchain.com/oss/python/langgraph/interrupts and https://docs.langchain.com/oss/python/langgraph/checkpointers

[12] HHS. Guidance on HIPAA and Cloud Computing. https://www.hhs.gov/hipaa/for-professionals/special-topics/health-information-technology/cloud-computing/index.html

[13] Synthea. Synthetic patient generation project. https://synthetichealth.github.io/synthea/
