/**
 * Pure view-model logic for the case workspace: checklist tree, counts, filters, pipeline steps.
 * No React, no I/O, so it is trivially unit-testable.
 */
import type {
  EffectiveFinding,
  EvidenceOut,
  FactOut,
  FindingOut,
  FindingStatus,
  RequirementNode,
  RunDetail,
} from '@/api'

export type RunEvent = NonNullable<RunDetail['stages']>[number]

/** Display order of finding statuses (PRD "Evidence status semantics"). */
export const FINDING_STATUS_ORDER: FindingStatus[] = [
  'supported',
  'insufficient',
  'not_found',
  'conflicting',
  'needs_review',
  'not_applicable',
]

export const isLeafFinding = (f: FindingOut | null | undefined): boolean =>
  f?.calculation_details?.kind === 'leaf'

/* ----------------------------------------------------------------------------------------- */
/* Checklist tree                                                                            */
/* ----------------------------------------------------------------------------------------- */

export interface ChecklistItem {
  key: string
  title: string
  node: RequirementNode | null
  finding: FindingOut
  effective: EffectiveFinding | undefined
  /** Status after review (falls back to the machine status). */
  status: FindingStatus
  originalStatus: FindingStatus
  marker: string
  openItem: boolean
  isLeaf: boolean
  children: ChecklistItem[]
}

function makeItem(
  node: RequirementNode | null,
  finding: FindingOut,
  effective: EffectiveFinding | undefined,
  children: ChecklistItem[],
): ChecklistItem {
  return {
    key: finding.requirement_key,
    title: node?.description ?? finding.requirement_key,
    node,
    finding,
    effective,
    status: effective?.effective_status ?? finding.status,
    originalStatus: effective?.original_status ?? finding.status,
    marker: effective?.review_marker ?? 'not_reviewed',
    openItem: !!effective?.open_item,
    isLeaf: isLeafFinding(finding),
    children,
  }
}

/**
 * Build the checklist in POLICY order. Nodes without a finding are skipped. If the policy tree
 * is unavailable, fall back to the findings in the order the API returned them (flat).
 * Returns the root items (the synthetic `ROOT` node is returned as the single root when present).
 */
export function buildChecklist(
  policyRoot: RequirementNode | undefined,
  findings: FindingOut[],
  effective: EffectiveFinding[] | undefined,
): ChecklistItem[] {
  const byKey = new Map(findings.map((f) => [f.requirement_key, f]))
  const eff = new Map((effective ?? []).map((e) => [e.requirement_key, e]))

  if (policyRoot && byKey.has(policyRoot.key)) {
    const walk = (node: RequirementNode): ChecklistItem | null => {
      const finding = byKey.get(node.key)
      if (!finding) return null
      const kids = (node.children ?? []).map(walk).filter((c): c is ChecklistItem => c !== null)
      return makeItem(node, finding, eff.get(node.key), kids)
    }
    const root = walk(policyRoot)
    if (root) return [root]
  }
  return findings.map((f) => makeItem(null, f, eff.get(f.requirement_key), []))
}

/** All leaf items in depth-first policy order. */
export function leavesOf(items: ChecklistItem[]): ChecklistItem[] {
  const out: ChecklistItem[] = []
  const visit = (i: ChecklistItem) => {
    if (i.isLeaf) out.push(i)
    i.children.forEach(visit)
  }
  items.forEach(visit)
  return out
}

export function findItem(items: ChecklistItem[], key: string | null | undefined) {
  if (!key) return undefined
  let hit: ChecklistItem | undefined
  const visit = (i: ChecklistItem) => {
    if (i.key === key) hit = i
    i.children.forEach(visit)
  }
  items.forEach(visit)
  return hit
}

export type StatusCounts = Record<FindingStatus, number>

export function leafCounts(leaves: ChecklistItem[]): StatusCounts {
  const counts = Object.fromEntries(FINDING_STATUS_ORDER.map((s) => [s, 0])) as StatusCounts
  for (const l of leaves) counts[l.status] += 1
  return counts
}

/* ----------------------------------------------------------------------------------------- */
/* Filtering + flattening for the list                                                       */
/* ----------------------------------------------------------------------------------------- */

export type ChecklistFilter = 'all' | 'open' | FindingStatus

export function parseFilter(raw: string | null): ChecklistFilter {
  if (raw === 'open') return 'open'
  return (FINDING_STATUS_ORDER as string[]).includes(raw ?? '') ? (raw as FindingStatus) : 'all'
}

export const leafMatches = (l: ChecklistItem, f: ChecklistFilter) =>
  f === 'all' ? true : f === 'open' ? l.openItem : l.status === f

export type ChecklistRow =
  | { type: 'section'; item: ChecklistItem; depth: number; collapsed: boolean; leafCount: number }
  | { type: 'leaf'; item: ChecklistItem; depth: number }

/**
 * Flatten the tree into display rows. Groups/gates become section rows, leaves become selectable
 * rows. The synthetic root is not shown as a row. Sections with no matching leaf are dropped;
 * collapsed sections hide their children (only while the filter is `all`).
 */
export function flattenChecklist(
  roots: ChecklistItem[],
  filter: ChecklistFilter,
  isCollapsed: (item: ChecklistItem) => boolean,
): ChecklistRow[] {
  const rows: ChecklistRow[] = []
  const matchingLeaves = (i: ChecklistItem): number =>
    i.isLeaf
      ? leafMatches(i, filter)
        ? 1
        : 0
      : i.children.reduce((n, c) => n + matchingLeaves(c), 0)

  const visit = (i: ChecklistItem, depth: number) => {
    if (i.isLeaf) {
      if (leafMatches(i, filter)) rows.push({ type: 'leaf', item: i, depth })
      return
    }
    const count = matchingLeaves(i)
    if (count === 0) return
    const collapsed = filter === 'all' && isCollapsed(i)
    rows.push({ type: 'section', item: i, depth, collapsed, leafCount: count })
    if (!collapsed) i.children.forEach((c) => visit(c, depth + 1))
  }

  for (const r of roots) {
    // The root (key ROOT, has children) is an implicit container.
    if (!r.isLeaf && r.children.length > 0 && r.key === 'ROOT') {
      r.children.forEach((c) => visit(c, 0))
    } else {
      visit(r, 0)
    }
  }
  return rows
}

/** The key of the requirement a keyboard user should land on first. */
export function defaultSelection(leaves: ChecklistItem[]): string | undefined {
  return (leaves.find((l) => l.openItem) ?? leaves[0])?.key
}

/* ----------------------------------------------------------------------------------------- */
/* Evidence                                                                                  */
/* ----------------------------------------------------------------------------------------- */

export const EVIDENCE_GROUPS = [
  { relationship: 'supports', label: 'Supports', hint: 'Evidence that satisfies the requirement' },
  {
    relationship: 'contradicts',
    label: 'Contradicts',
    hint: 'Evidence that conflicts with the requirement or other evidence',
  },
  {
    relationship: 'contextual',
    label: 'Context',
    hint: 'Related facts that neither support nor contradict',
  },
] as const

export function groupEvidence(evidence: EvidenceOut[]) {
  return EVIDENCE_GROUPS.map((g) => ({
    ...g,
    items: evidence.filter((e) => e.relationship === g.relationship),
  })).filter((g) => g.items.length > 0)
}

export function factById(facts: FactOut[] | undefined, id: string) {
  return facts?.find((f) => f.id === id)
}

/**
 * Trim a long segment to a window around [start, end) so evidence cards stay compact.
 * Returns adjusted offsets. Short texts are returned unchanged.
 */
export function excerptAround(
  text: string,
  span: [number, number] | null,
  radius = 260,
): {
  text: string
  start: number | null
  end: number | null
  trimmedStart: boolean
  trimmedEnd: boolean
} {
  if (!span || text.length <= radius * 2 + (span[1] - span[0])) {
    return {
      text,
      start: span?.[0] ?? null,
      end: span?.[1] ?? null,
      trimmedStart: false,
      trimmedEnd: false,
    }
  }
  const from = Math.max(0, span[0] - radius)
  const to = Math.min(text.length, span[1] + radius)
  return {
    text: text.slice(from, to),
    start: span[0] - from,
    end: span[1] - from,
    trimmedStart: from > 0,
    trimmedEnd: to < text.length,
  }
}

/* ----------------------------------------------------------------------------------------- */
/* Pipeline                                                                                  */
/* ----------------------------------------------------------------------------------------- */

export const PIPELINE_STEPS = [
  { stage: 'validate_case', label: 'Validate case' },
  { stage: 'extract_documents', label: 'Read documents' },
  { stage: 'extract_facts', label: 'Extract facts' },
  { stage: 'validate_evidence', label: 'Validate citations' },
  { stage: 'evaluate_requirements', label: 'Evaluate requirements' },
  { stage: 'persist_findings', label: 'Save findings' },
  { stage: 'await_review', label: 'Await review' },
  { stage: 'finalize_report', label: 'Finalize report' },
] as const

export const stageLabel = (stage: string | null | undefined): string =>
  PIPELINE_STEPS.find((s) => s.stage === stage)?.label ??
  (stage === 'terminate_run' ? 'Terminate run' : stage ? stage.replace(/_/g, ' ') : 'Unknown stage')

export type StepState = 'done' | 'active' | 'pending' | 'failed'
export interface PipelineStep {
  stage: string
  label: string
  state: StepState
  detail?: string
  durationMs?: number
}

function stepDetail(stage: string, detail: Record<string, unknown>): string | undefined {
  const n = (k: string) => (typeof detail[k] === 'number' ? (detail[k] as number) : undefined)
  switch (stage) {
    case 'extract_documents':
      return n('readable') !== undefined
        ? `${n('readable')} readable, ${n('unreadable') ?? 0} unreadable`
        : undefined
    case 'extract_facts':
      return n('facts') !== undefined ? `${n('facts')} facts` : undefined
    case 'validate_evidence':
      return n('validated') !== undefined ? `${n('validated')} citations verified` : undefined
    case 'persist_findings':
      return n('findings') !== undefined ? `${n('findings')} findings` : undefined
    default:
      return undefined
  }
}

/** Derive the stepper from the run's stage events. */
export function pipelineSteps(run: Pick<RunDetail, 'status' | 'stage' | 'stages'>): PipelineStep[] {
  const events = run.stages ?? []
  const steps: PipelineStep[] = PIPELINE_STEPS.map(({ stage, label }) => {
    const started = events.find((e) => e.stage === stage && e.event_type === 'stage_started')
    const completed = events.find((e) => e.stage === stage && e.event_type === 'stage_completed')
    const errored = events.some((e) => e.stage === stage && e.event_type === 'error')
    let state: StepState = 'pending'
    if (stage === 'await_review') {
      if (run.status === 'awaiting_review') state = 'active'
      else if (run.status === 'finalizing' || run.status === 'completed') state = 'done'
    } else if (errored || (run.status === 'failed' && run.stage === stage && !completed)) {
      state = 'failed'
    } else if (completed) state = 'done'
    else if (started) state = 'active'
    return {
      stage,
      label,
      state,
      detail: completed ? stepDetail(stage, completed.detail) : undefined,
      durationMs:
        started && completed
          ? Math.max(
              0,
              new Date(completed.created_at).getTime() - new Date(started.created_at).getTime(),
            )
          : undefined,
    }
  })
  // Between stages (or just claimed by the worker): mark the first pending step as active.
  if (
    (run.status === 'running' || run.status === 'finalizing') &&
    !steps.some((s) => s.state === 'active' || s.state === 'failed')
  ) {
    const next = steps.find((s) => s.state === 'pending')
    if (next) next.state = 'active'
  }
  return steps
}

/* ----------------------------------------------------------------------------------------- */
/* Calculation details                                                                       */
/* ----------------------------------------------------------------------------------------- */

const RULE_LABELS: Record<string, string> = {
  fact_present: 'A matching fact is documented',
  explicit_duration_at_least: 'Explicit duration meets the minimum',
  event_within_days_before_request: 'Event falls within the allowed window before the request',
  laterality_consistent: 'Documented side matches the side on the order',
  applicability: 'Pathway applies to this case',
  all: 'All child requirements must hold',
  any: 'At least one child requirement must hold',
  inherited_from_gate: 'Inherited from its gate',
}
export const ruleLabel = (rule: string) =>
  RULE_LABELS[rule] ?? rule.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())

const REASON_LABELS: Record<string, string> = {
  meets_all_constraints: 'Meets all constraints',
  same_side: 'Same side as the order',
  opposite_side: 'Opposite side to the order',
  no_explicit_duration: 'No explicit duration stated',
}
export const reasonLabel = (reason: string) =>
  REASON_LABELS[reason] ?? reason.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())

const OUTCOME_LABELS: Record<string, { label: string; tone: 'green' | 'red' | 'amber' | 'slate' }> =
  {
    support: { label: 'Supports', tone: 'green' },
    contradict: { label: 'Contradicts', tone: 'red' },
    unmet: { label: 'Unmet', tone: 'amber' },
  }
export const outcomeMeta = (outcome: string) =>
  OUTCOME_LABELS[outcome] ?? {
    label: outcome.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()),
    tone: 'slate' as const,
  }

export const humanizeKey = (k: string) => k.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())

/** Render an arbitrary JSON scalar/array as short text for a parameter table. */
export function formatValue(v: unknown): string {
  if (v === null || v === undefined) return 'Any'
  if (Array.isArray(v)) return v.length ? v.map(formatValue).join(', ') : 'None'
  if (typeof v === 'boolean') return v ? 'Yes' : 'No'
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

/** Open-item statuses reviewers must still resolve. */
export const REVIEWABLE_RUN_STATUS = 'awaiting_review'
