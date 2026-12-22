import type { ManifestDocument, ReportSnapshot, RunDetail, RunListItem, Stats } from '@/api'

/** Synthetic fixtures for the runs / history / report / dashboard tests. */
export const CASE_ID = '22222222-2222-4222-8222-222222222221'
export const RUN1 = '33333333-3333-4333-8333-333333333331'
export const RUN2 = '33333333-3333-4333-8333-333333333332'

export const doc = (name: string, sha: string, ordinal = 0): ManifestDocument => ({
  document_id: `d-${name}`,
  filename: name,
  sha256: sha.repeat(64).slice(0, 64),
  processing_status: 'processed',
  error_code: null,
  ordinal,
})

export const runItems: RunListItem[] = [
  {
    id: RUN2,
    case_id: CASE_ID,
    synthetic_patient_ref: 'SYN-0001',
    status: 'awaiting_review',
    review_status: 'unreviewed',
    stage: 'persist_findings',
    execution_mode: 'demo',
    model_id: 'demo-fixtures',
    error_code: null,
    created_at: '2026-12-22T10:05:00Z',
    started_at: '2026-12-22T10:05:01Z',
    completed_at: null,
  },
  {
    id: RUN1,
    case_id: CASE_ID,
    synthetic_patient_ref: 'SYN-0001',
    status: 'failed',
    review_status: 'unreviewed',
    stage: 'extract_facts',
    execution_mode: 'llm',
    model_id: 'claude-test',
    error_code: 'PROVIDER_UNAVAILABLE',
    created_at: '2026-12-21T10:05:00Z',
    started_at: '2026-12-21T10:05:01Z',
    completed_at: '2026-12-21T10:05:04Z',
  },
]

const event = (id: number, stage: string | null, event_type: string, at: string, detail = {}) => ({
  id,
  stage,
  event_type: event_type as 'stage_started',
  detail,
  created_at: `2026-12-21T10:05:${at}Z`,
})

const base = (r: RunListItem): RunDetail => ({
  id: r.id,
  case_id: r.case_id,
  status: r.status,
  review_status: r.review_status,
  stage: r.stage,
  execution_mode: r.execution_mode,
  error_code: r.error_code,
  created_at: r.created_at,
  started_at: r.started_at,
  completed_at: r.completed_at,
  policy_version_id: 'p1',
  pipeline_version: '2',
  config_hash: 'c'.repeat(64),
  model_id: r.model_id,
  prompt_version: null,
  usage: {
    llm_calls: 2,
    input_tokens: 1200,
    output_tokens: 340,
    calls: { a: { cache_hit: true, duration_ms: 5 }, b: { cache_hit: false, duration_ms: 900 } },
  },
  completeness: {},
  error_detail: null,
  stages: [],
  manifest: [],
  facts: [],
  findings: [],
})

export const runDetails: Record<string, RunDetail> = {
  [RUN1]: {
    ...base(runItems[1]!),
    error_detail: 'Provider returned 503 after retries',
    manifest: [doc('01_visit.txt', 'a', 0), doc('02_old_note.txt', 'b', 1)],
    stages: [
      event(1, 'validate_case', 'stage_started', '01.000'),
      event(2, 'validate_case', 'stage_completed', '01.100'),
      event(3, 'extract_facts', 'stage_started', '01.200'),
      event(4, 'extract_facts', 'retry', '02.000'),
      event(5, 'extract_facts', 'retry', '03.000'),
      event(6, 'extract_facts', 'error', '04.200'),
    ],
  },
  [RUN2]: {
    ...base(runItems[0]!),
    manifest: [doc('01_visit.txt', 'a', 0), doc('03_new_note.txt', 'd', 1)],
    stages: [
      event(10, 'validate_case', 'stage_started', '01.000'),
      event(11, 'validate_case', 'stage_completed', '01.100'),
      event(12, 'extract_facts', 'stage_started', '01.200'),
      event(13, 'extract_facts', 'llm_call', '03.000'),
      event(14, 'extract_facts', 'stage_completed', '03.200', { facts: 5 }),
    ],
  },
}

export const stats: Stats = {
  cases_total: 128,
  runs_total: 140,
  runs_by_status: {
    queued: 1,
    running: 2,
    awaiting_review: 9,
    finalizing: 0,
    completed: 120,
    failed: 7,
    cancelled: 1,
  },
  latest_run_by_status: {
    queued: 1,
    running: 2,
    awaiting_review: 9,
    finalizing: 0,
    completed: 100,
    failed: 5,
    cancelled: 1,
  },
  latest_run_by_review_status: {
    unreviewed: 12,
    in_progress: 0,
    reviewed_with_open_items: 3,
    reviewed: 103,
  },
  cases_without_runs: 10,
  open_review_count: 9,
}

export const snap = (
  kind: 'original' | 'reviewed',
  format: 'json' | 'html',
  cutoff: number,
  hash: string,
): ReportSnapshot => ({
  id: `s-${kind}-${format}-${cutoff}`,
  run_id: RUN1,
  kind,
  format,
  review_cutoff_seq: cutoff,
  content_hash: hash,
  storage_key: 'k',
  pipeline_version: '2',
  created_at: '2026-12-22T10:00:00Z',
})

export const reportJson = {
  report_kind: 'reviewed',
  review_status: 'reviewed',
  review_cutoff_seq: 3,
  content_sha256: 'e'.repeat(64),
  case: { synthetic_patient_ref: 'SYN-0001' },
  policy: { policy_number: 'DHP-RAD-014', version: 2, config_hash: 'f'.repeat(64) },
  run: { pipeline_version: '2' },
}
