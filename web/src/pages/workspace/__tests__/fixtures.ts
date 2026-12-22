import { http, HttpResponse } from 'msw'
import type {
  CaseDetail,
  DocumentOut,
  PolicyVersionDetail,
  RequirementNode,
  RunDetail,
  RunReview,
  RunSummary,
  SegmentList,
} from '@/api'
import { server } from '@/test/server'

/** Synthetic fixtures for the workspace tests (all refs start with SYN-). */
export const CASE_ID = '22222222-2222-4222-8222-222222222221'
export const POLICY_ID = '11111111-1111-4111-8111-111111111111'
export const RUN_ID = '33333333-3333-4333-8333-333333333331'
export const DOC_ID = '44444444-4444-4444-8444-444444444441'
export const SEG_1 = '55555555-5555-4555-8555-555555555551'
export const SEG_2 = '55555555-5555-4555-8555-555555555552'
const F_NI1 = '66666666-6666-4666-8666-666666666661'
const F_NI2 = '66666666-6666-4666-8666-666666666662'

const node = (
  key: string,
  node_type: RequirementNode['node_type'],
  description: string,
  children?: RequirementNode[],
): RequirementNode => ({
  id: `00000000-0000-4000-8000-${key.replace(/\W/g, '').padEnd(12, '0').slice(0, 12)}`,
  key,
  node_type,
  description,
  rule_config: {},
  source_locator: {},
  clarification_question: null,
  children,
})

export const policyDetail: PolicyVersionDetail = {
  id: POLICY_ID,
  payer: 'Demo Health Plan (fictional)',
  policy_number: 'DHP-RAD-014',
  version: 2,
  title: 'Outpatient Knee MRI Documentation Policy',
  mode: 'fictional_demo',
  review_status: 'confirmed',
  config_hash: 'a'.repeat(64),
  effective_date: null,
  source_url: null,
  retrieved_at: null,
  source_hash: 'b'.repeat(64),
  scope: {},
  reviewer_ref: 'reviewer:demo',
  reviewed_at: null,
  requirements: node('ROOT', 'all', 'Knee MRI documentation requirements', [
    node('GATE.NI', 'applicability', 'Pathway: non-injury persistent knee pain', [
      node('NI', 'all', 'Non-injury persistent knee pain criteria', [
        node('NI.1', 'predicate', 'Persistent knee symptoms documented'),
        node('NI.2', 'predicate', 'Laterality consistent with the order'),
      ]),
    ]),
    node('GATE.AI', 'applicability', 'Pathway: acute knee injury', [
      node('AI', 'all', 'Acute knee injury criteria', [
        node('AI.1', 'predicate', 'Injury event documented'),
      ]),
    ]),
  ]),
}

export const caseDetail: CaseDetail = {
  id: CASE_ID,
  synthetic_patient_ref: 'SYN-0003',
  procedure: 'knee_mri',
  laterality: 'left',
  request_date: '2026-11-12',
  selected_pathway: 'non_injury_persistent_pain',
  scope_status: 'supported',
  policy_version_id: POLICY_ID,
  created_at: '2026-12-20T10:00:00Z',
  policy_version: {
    id: POLICY_ID,
    payer: policyDetail.payer,
    policy_number: 'DHP-RAD-014',
    version: 2,
    title: policyDetail.title,
    mode: 'fictional_demo',
    review_status: 'confirmed',
    config_hash: 'a'.repeat(64),
    effective_date: null,
  },
  document_counts: { total: 2, processed: 2, failed: 0 },
}

export const documents: DocumentOut[] = [
  {
    id: DOC_ID,
    case_id: CASE_ID,
    original_filename: '01_office_visit.txt',
    sha256: 'c'.repeat(64),
    media_type: 'text/plain',
    size_bytes: 400,
    page_count: null,
    processing_status: 'processed',
    error_code: null,
    error_detail: null,
    extraction_version: '1',
    warnings: [],
    created_at: '2026-12-20T10:01:00Z',
  },
]

export const SEGMENT_TEXT =
  'Exam: Rt knee: trace effusion, tender lateral joint line. Neurovascularly intact.'
export const QUOTE = 'Rt knee: trace effusion, tender lateral joint line'
export const segments: SegmentList = {
  document: documents[0]!,
  segments: [
    {
      id: SEG_1,
      ordinal: 0,
      page_number: null,
      section_label: 'section 1',
      text: 'L knee pain, ongoing since spring',
      doc_char_start: 0,
      doc_char_end: 33,
      text_hash: 'd'.repeat(64),
    },
    {
      id: SEG_2,
      ordinal: 1,
      page_number: null,
      section_label: 'section 2',
      text: SEGMENT_TEXT,
      doc_char_start: 34,
      doc_char_end: 34 + SEGMENT_TEXT.length,
      text_hash: 'e'.repeat(64),
    },
  ],
}

type Finding = NonNullable<RunDetail['findings']>[number]
const finding = (
  id: string,
  requirement_key: string,
  status: Finding['status'],
  calc: Record<string, unknown>,
  evidence: Finding['evidence'] = [],
  extra: Partial<Finding> = {},
): Finding => ({
  id,
  requirement_key,
  status,
  explanation: `Explanation for ${requirement_key}`,
  clarification_question: null,
  calculation_details: calc,
  evidence,
  ...extra,
})

export const findings: Finding[] = [
  finding('f0', 'ROOT', 'conflicting', {
    kind: 'all',
    rule: 'all',
    children: { 'GATE.NI': 'conflicting' },
  }),
  finding('f1', 'GATE.NI', 'conflicting', {
    kind: 'applicability',
    rule: 'applicability',
    applies: true,
  }),
  finding('f2', 'NI', 'conflicting', {
    kind: 'all',
    rule: 'all',
    children: { 'NI.1': 'supported', 'NI.2': 'conflicting' },
  }),
  finding(
    F_NI1,
    'NI.1',
    'supported',
    { kind: 'leaf', rule: 'fact_present', facts: [], params: {} },
    [
      {
        fact_id: 'fact-1',
        ref: 'F1',
        relationship: 'supports',
        quote: 'L knee pain, ongoing since spring',
        document_id: DOC_ID,
        filename: '01_office_visit.txt',
        segment_id: SEG_1,
        page_number: null,
        char_start: 0,
        char_end: 33,
      },
    ],
  ),
  finding(
    F_NI2,
    'NI.2',
    'conflicting',
    {
      kind: 'leaf',
      rule: 'laterality_consistent',
      params: { body_site: 'knee' },
      order_laterality: 'left',
      facts: [
        { fact_id: 'F1', outcome: 'support', reason: 'same_side', fact_laterality: 'left' },
        { fact_id: 'F5', outcome: 'contradict', reason: 'opposite_side', fact_laterality: 'right' },
      ],
    },
    [
      {
        fact_id: 'fact-5',
        ref: 'F5',
        relationship: 'contradicts',
        quote: QUOTE,
        document_id: DOC_ID,
        filename: '01_office_visit.txt',
        segment_id: SEG_2,
        page_number: null,
        char_start: 6,
        char_end: 6 + QUOTE.length,
      },
    ],
    { clarification_question: 'Which knee do the notes refer to?' },
  ),
  finding('f5', 'GATE.AI', 'not_applicable', {
    kind: 'applicability',
    rule: 'applicability',
    applies: false,
  }),
  finding('f6', 'AI', 'not_applicable', {
    kind: 'all',
    rule: 'inherited_from_gate',
    gate: 'GATE.AI',
  }),
  finding('f7', 'AI.1', 'not_applicable', {
    kind: 'leaf',
    rule: 'fact_present',
    facts: [],
    params: {},
  }),
]

export const runDetail: RunDetail = {
  id: RUN_ID,
  case_id: CASE_ID,
  status: 'awaiting_review',
  review_status: 'unreviewed',
  stage: 'persist_findings',
  execution_mode: 'demo',
  error_code: null,
  created_at: '2026-12-22T19:01:54Z',
  started_at: '2026-12-22T19:01:55Z',
  completed_at: null,
  policy_version_id: POLICY_ID,
  pipeline_version: '2',
  config_hash: 'f'.repeat(64),
  model_id: 'demo-fixtures',
  prompt_version: null,
  usage: {},
  completeness: {
    documents_total: 2,
    documents_readable: 2,
    unreadable_documents: [],
    document_warnings: [],
  },
  error_detail: null,
  stages: [],
  manifest: [],
  facts: [],
  findings,
}

export const runSummary = (r: RunDetail): RunSummary => ({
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
})

export const reviewState = (overrides: Partial<RunReview> = {}): RunReview => ({
  run_id: RUN_ID,
  run_status: 'awaiting_review',
  review_status: 'unreviewed',
  cutoff_seq: 0,
  actions: [],
  open_items: ['NI.2'],
  findings: findings.map((f) => ({
    finding_id: f.id,
    requirement_key: f.requirement_key,
    original_status: f.status,
    effective_status: f.status,
    review_marker: 'not_reviewed',
    latest_action_seq: null,
    open_follow_up: false,
    open_item: f.requirement_key === 'NI.2',
  })),
  ...overrides,
})

interface Mocks {
  run?: RunDetail
  caseData?: CaseDetail
  reviews?: RunReview
}

/** Install the workspace endpoints on the shared MSW server. Returns the effective run. */
export function mockWorkspace({ run = runDetail, caseData = caseDetail, reviews }: Mocks = {}) {
  server.use(
    http.get(`*/api/cases/${CASE_ID}`, () => HttpResponse.json(caseData)),
    http.get(`*/api/cases/${CASE_ID}/documents`, () => HttpResponse.json(documents)),
    http.get(`*/api/cases/${CASE_ID}/runs`, () => HttpResponse.json([runSummary(run)])),
    http.get(`*/api/runs/${run.id}`, () => HttpResponse.json(run)),
    http.get(`*/api/runs/${run.id}/reviews`, () => HttpResponse.json(reviews ?? reviewState())),
    http.get(`*/api/policy-versions/${POLICY_ID}`, () => HttpResponse.json(policyDetail)),
    http.get(`*/api/documents/${DOC_ID}/segments`, () => HttpResponse.json(segments)),
  )
  return run
}
