import type { PolicyVersionDetail, PolicyVersionSummary, RequirementNode } from '@/api'

const node = (
  key: string,
  node_type: RequirementNode['node_type'],
  description: string,
  extra: Partial<RequirementNode> = {},
): RequirementNode => ({
  id: `00000000-0000-4000-8000-${key.replace(/\W/g, '').padEnd(12, '0').slice(0, 12)}`,
  key,
  node_type,
  description,
  rule_config: {},
  source_locator: {},
  clarification_question: null,
  children: [],
  ...extra,
})

export const requirements = (windowDays = 60): RequirementNode =>
  node('ROOT', 'all', 'Knee MRI documentation requirements', {
    children: [
      node('GATE.NI', 'applicability', 'Pathway: non-injury persistent knee pain', {
        rule_config: { case_field: 'pathway', equals: 'non_injury_persistent_pain' },
        children: [
          node('NI', 'all', 'Non-injury criteria', {
            children: [
              node('NI.2', 'predicate', 'Conservative treatment of at least 28 days', {
                rule_config: {
                  name: 'explicit_duration_at_least',
                  min_days: 28,
                  fact_type: 'conservative_treatment',
                  temporal_states: ['completed', 'ongoing'],
                },
                source_locator: { ref: 'DHP-RAD-014 §2.2' },
                clarification_question: 'Is there an existing note documenting the duration?',
              }),
              node('NI.4', 'predicate', `Knee radiograph within ${windowDays} days`, {
                rule_config: {
                  name: 'event_within_days_before_request',
                  max_days: windowDays,
                  body_site: 'knee',
                  imaging_modality: 'xray',
                },
              }),
            ],
          }),
        ],
      }),
      node('ANY.X', 'any', 'Alternative evidence', {
        children: [
          node('ALT.1', 'predicate', 'Alternative leaf', {
            rule_config: {
              name: 'fact_present',
              fact_type: 'symptom',
              body_site: 'knee',
              temporal_states: ['ongoing'],
            },
          }),
        ],
      }),
      node('GATE.AI', 'applicability', 'Pathway: acute knee injury', {
        rule_config: { case_field: 'pathway', equals: 'acute_injury' },
        children: [
          node('AI.1', 'predicate', 'Injury event documented', {
            rule_config: { name: 'fact_present', fact_type: 'injury_event', body_site: 'knee' },
          }),
        ],
      }),
    ],
  })

export const summary = (over: Partial<PolicyVersionSummary> = {}): PolicyVersionSummary => ({
  id: '11111111-1111-4111-8111-111111111111',
  payer: 'Demo Health Plan (fictional)',
  policy_number: 'DHP-RAD-014',
  version: 1,
  title: 'Outpatient Knee MRI Documentation Policy',
  mode: 'fictional_demo',
  review_status: 'confirmed',
  config_hash: 'a'.repeat(64),
  effective_date: null,
  ...over,
})

export const detail = (
  over: Partial<PolicyVersionDetail> = {},
  windowDays = 60,
): PolicyVersionDetail => ({
  ...summary(),
  source_url: 'docs/policy-scope.md',
  retrieved_at: '2026-12-17',
  source_hash: 'b'.repeat(64),
  scope: { procedure: 'knee_mri', supported_pathways: ['non_injury_persistent_pain'] },
  reviewer_ref: 'seed:policy-maintainer',
  reviewed_at: '2026-12-17T22:00:00Z',
  requirements: requirements(windowDays),
  ...over,
})

export const v1 = summary()
export const v2 = summary({
  id: '22222222-2222-4222-8222-222222222222',
  version: 2,
  review_status: 'proposed',
  config_hash: 'c'.repeat(64),
})
export const v1Detail = detail()
export const v2Detail = detail({ ...v2, reviewer_ref: null, reviewed_at: null }, 90)
