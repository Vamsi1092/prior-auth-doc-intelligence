/**
 * Turns a requirement node's machine config (`rule_config`) into plain language, and diffs two
 * policy versions. Pure functions: no React, no I/O. Rule names come from the backend's
 * predicate catalogue; an unknown rule degrades to a readable "name + parameters" line instead
 * of hiding information.
 */
import type { RequirementNode } from '@/api'
import { pathwayLabel } from '@/lib/labels'

type Config = Record<string, unknown>

const FACT_NOUN: Record<string, string> = {
  symptom: 'symptoms',
  conservative_treatment: 'conservative treatment',
  treatment_response: 'the response to treatment',
  imaging_study: 'an imaging study',
  physical_exam_finding: 'a physical examination finding',
  injury_event: 'the injury event',
}
const TEMPORAL: Record<string, string> = {
  ongoing: 'ongoing',
  completed: 'completed',
  planned: 'planned',
  historical: 'historical',
  denied: 'denied',
}
const MODALITY: Record<string, string> = { xray: 'X-ray', mri: 'MRI', ct: 'CT' }

const str = (v: unknown): string | null => (typeof v === 'string' && v ? v : null)
const num = (v: unknown): number | null => (typeof v === 'number' ? v : null)
const list = (v: unknown): string[] =>
  Array.isArray(v) ? v.filter((x) => typeof x === 'string') : []
const humanizeWord = (v: string) => v.replace(/_/g, ' ')
const days = (n: number) => `${n} day${n === 1 ? '' : 's'}`

function joinOr(items: string[]): string {
  if (items.length <= 1) return items[0] ?? ''
  return `${items.slice(0, -1).join(', ')} or ${items[items.length - 1]}`
}

/** Plain-language sentence for a predicate leaf. */
export function describeRule(config: Config): string {
  const name = str(config.name)
  const site = str(config.body_site)
  const siteWord = site ? `${site} ` : ''
  const factType = str(config.fact_type)
  const states = list(config.temporal_states).map((s) => TEMPORAL[s] ?? humanizeWord(s))

  switch (name) {
    case 'fact_present': {
      if (factType === 'symptom' && states.length === 1 && states[0] === 'ongoing') {
        return `A note documents current (ongoing) ${siteWord}symptoms.`
      }
      if (factType === 'treatment_response' || config.require_known_response === true) {
        return 'A note documents how the symptoms responded to treatment: improved, no improvement or worse.'
      }
      const noun = (factType && FACT_NOUN[factType]) || humanizeWord(factType ?? 'finding')
      const when = states.length ? ` (${joinOr(states)})` : ''
      return `A note documents ${siteWord}${noun}${when}.`
    }
    case 'explicit_duration_at_least': {
      const min = num(config.min_days)
      const noun = (factType && FACT_NOUN[factType]) || 'treatment'
      const when = states.length ? `, ${joinOr(states)}` : ''
      return `A single note states a ${noun} duration of at least ${min === null ? 'N days' : days(min)}${when}. Separate durations are never added up, and a duration is never worked out from the gap between notes.`
    }
    case 'event_within_days_before_request': {
      const max = num(config.max_days)
      const modality = str(config.imaging_modality)
      const what = `${siteWord}${modality ? (MODALITY[modality] ?? modality) : 'imaging study'}`
      return `A ${what} report with an explicit date, 0 to ${max === null ? 'N days' : days(max)} before the request date. Undated, unreadable-date or planned studies do not count.`
    }
    case 'laterality_consistent':
      return `Notes about the ${site ?? 'body site'} (${joinOr(list(config.fact_types).map(humanizeWord)) || 'findings'}) refer to the same side as the order. A note about the other side is flagged as conflicting until a person resolves it.`
    default: {
      const entries = Object.entries(config).filter(([k]) => k !== 'name')
      const params = entries.map(([k, v]) => `${humanizeWord(k)}: ${JSON.stringify(v)}`).join('; ')
      return `${name ? humanizeWord(name) : 'Custom rule'}${params ? ` (${params})` : ''}.`
    }
  }
}

/** Plain-language gate label, e.g. "Applies when pathway is Non-injury persistent pain". */
export function describeGate(config: Config): string {
  const field = str(config.case_field) ?? 'case'
  const equals = config.equals
  if (typeof equals === 'string') {
    const value = field === 'pathway' ? pathwayLabel(equals) : humanizeWord(equals)
    return `Applies when ${humanizeWord(field)} is ${value}`
  }
  return 'Applies when the gate condition holds'
}

export const GROUP_LABEL = {
  all: { label: 'All of', hint: 'Every applicable part below must be met.' },
  any: { label: 'Any of', hint: 'At least one part below must be met.' },
} as const

/** Pathway a gate node applies to (for scope marking), if it gates on pathway. */
export function gatePathway(node: RequirementNode): string | null {
  const c = node.rule_config as Config
  return str(c.case_field) === 'pathway' ? str(c.equals) : null
}

const PARAM_LABEL: Record<string, string> = {
  min_days: 'Minimum duration (days)',
  max_days: 'Window before request (days)',
  body_site: 'Body site',
  fact_type: 'Fact type',
  temporal_states: 'Temporal states',
  imaging_modality: 'Imaging modality',
  require_known_response: 'Response must be stated',
  fact_types: 'Fact types',
  equals: 'Equals',
  case_field: 'Case field',
}
export const paramLabel = (k: string) => PARAM_LABEL[k] ?? humanizeWord(k)

const fmtValue = (v: unknown): string =>
  v === null || v === undefined
    ? 'none'
    : Array.isArray(v)
      ? v.map(String).join(', ')
      : typeof v === 'boolean'
        ? v
          ? 'yes'
          : 'no'
        : String(v)

/** Headline numeric parameters worth showing as chips on a leaf. */
export function keyParams(config: Config): { label: string; value: string }[] {
  const out: { label: string; value: string }[] = []
  const min = num(config.min_days)
  const max = num(config.max_days)
  if (min !== null) out.push({ label: 'min', value: days(min) })
  if (max !== null) out.push({ label: 'window', value: days(max) })
  return out
}

/** "DHP-RAD-014 §2.2" from `{ref: ...}`; otherwise "key: value" pairs. Empty object -> null. */
export function formatLocator(locator: Record<string, unknown>): string | null {
  const entries = Object.entries(locator)
  if (!entries.length) return null
  const [first] = entries
  if (entries.length === 1 && first && first[0] === 'ref' && typeof first[1] === 'string') {
    return first[1]
  }
  return entries
    .map(([k, v]) => `${k}: ${typeof v === 'string' ? v : JSON.stringify(v)}`)
    .join(' · ')
}

export type NodeChange = {
  key: string
  kind: 'changed' | 'added' | 'removed'
  title: string
  changes: { label: string; from: string; to: string }[]
}

function flatten(node: RequirementNode, into: Map<string, RequirementNode>) {
  into.set(node.key, node)
  for (const child of node.children ?? []) flatten(child, into)
}

/** Differences in leaf/gate parameters, wording and questions between two requirement trees. */
export function diffRequirements(base: RequirementNode, next: RequirementNode): NodeChange[] {
  const a = new Map<string, RequirementNode>()
  const b = new Map<string, RequirementNode>()
  flatten(base, a)
  flatten(next, b)
  const out: NodeChange[] = []
  for (const [key, node] of b) {
    const prev = a.get(key)
    if (!prev) {
      out.push({ key, kind: 'added', title: node.description, changes: [] })
      continue
    }
    const changes: NodeChange['changes'] = []
    const pc = prev.rule_config as Config
    const nc = node.rule_config as Config
    for (const p of new Set([...Object.keys(pc), ...Object.keys(nc)])) {
      if (JSON.stringify(pc[p]) !== JSON.stringify(nc[p])) {
        changes.push({ label: paramLabel(p), from: fmtValue(pc[p]), to: fmtValue(nc[p]) })
      }
    }
    if (prev.description !== node.description) {
      changes.push({ label: 'Title', from: prev.description, to: node.description })
    }
    if ((prev.clarification_question ?? null) !== (node.clarification_question ?? null)) {
      changes.push({
        label: 'Documentation question',
        from: prev.clarification_question ?? 'none',
        to: node.clarification_question ?? 'none',
      })
    }
    if (changes.length) out.push({ key, kind: 'changed', title: node.description, changes })
  }
  for (const [key, node] of a) {
    if (!b.has(key)) out.push({ key, kind: 'removed', title: node.description, changes: [] })
  }
  return out
}
