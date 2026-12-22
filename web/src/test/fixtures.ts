import type { CaseListItem, Health, PolicyVersionSummary } from '@/api'

/** Small synthetic fixtures (all refs start with SYN-). */
export const health: Health = {
  status: 'ok',
  api: 'ok',
  database: 'ok',
  version: '0.1.0',
  execution_mode: 'demo',
  llm_configured: false,
}

export const policy: PolicyVersionSummary = {
  id: '11111111-1111-4111-8111-111111111111',
  payer: 'Demo Health Plan (fictional)',
  policy_number: 'DHP-RAD-014',
  version: 2,
  title: 'Outpatient Knee MRI Documentation Policy',
  mode: 'fictional_demo',
  review_status: 'confirmed',
  config_hash: 'a'.repeat(64),
  effective_date: null,
}

export const caseItems: CaseListItem[] = [
  {
    id: '22222222-2222-4222-8222-222222222221',
    synthetic_patient_ref: 'SYN-0001',
    procedure: 'knee_mri',
    laterality: 'left',
    request_date: '2026-11-03',
    selected_pathway: 'non_injury_persistent_pain',
    scope_status: 'supported',
    policy_version_id: policy.id,
    created_at: '2026-12-20T10:00:00Z',
    document_counts: { total: 3, processed: 3, failed: 0 },
    latest_run: {
      id: '33333333-3333-4333-8333-333333333331',
      status: 'awaiting_review',
      review_status: 'unreviewed',
      created_at: '2026-12-20T10:05:00Z',
    },
  },
  {
    id: '22222222-2222-4222-8222-222222222222',
    synthetic_patient_ref: 'SYN-0002',
    procedure: 'knee_mri',
    laterality: 'right',
    request_date: '2026-11-05',
    selected_pathway: 'acute_injury',
    scope_status: 'unsupported',
    policy_version_id: policy.id,
    created_at: '2026-12-19T10:00:00Z',
    document_counts: { total: 2, processed: 1, failed: 1 },
    latest_run: null,
  },
]
