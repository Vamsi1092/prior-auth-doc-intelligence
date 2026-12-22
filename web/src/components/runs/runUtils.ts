import type { ManifestDocument, RunEvent } from '@/api'

/** "1.2 s", "340 ms", "2 m 05 s", "—" for missing. */
export function formatDuration(ms: number | null | undefined): string {
  if (ms == null || Number.isNaN(ms) || ms < 0) return '—'
  if (ms < 1000) return `${Math.round(ms)} ms`
  const s = ms / 1000
  if (s < 60) return `${s < 10 ? s.toFixed(1) : Math.round(s)} s`
  const m = Math.floor(s / 60)
  const rest = Math.round(s - m * 60)
  if (m < 60) return `${m} m ${String(rest).padStart(2, '0')} s`
  const h = Math.floor(m / 60)
  return `${h} h ${String(m - h * 60).padStart(2, '0')} m`
}

/** Wall-clock duration between two ISO timestamps; null when either is missing. */
export function durationMs(start: string | null | undefined, end: string | null | undefined) {
  if (!start || !end) return null
  const d = new Date(end).getTime() - new Date(start).getTime()
  return Number.isNaN(d) ? null : Math.max(d, 0)
}

export const stageLabel = (stage: string) =>
  stage.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())

// ----------------------------------------------------------------- manifest diff

export interface ManifestDiff {
  added: ManifestDocument[]
  removed: ManifestDocument[]
  /** Same filename, different content hash. */
  changed: { before: ManifestDocument; after: ManifestDocument }[]
  unchanged: ManifestDocument[]
}

/**
 * What changed in a run's inputs compared with the previous run. Documents are matched by
 * content hash first (identical bytes = unchanged even if renamed), then by filename (same
 * name, different bytes = changed).
 */
export function diffManifests(
  current: readonly ManifestDocument[],
  previous: readonly ManifestDocument[],
): ManifestDiff {
  const prevByHash = new Map(previous.map((d) => [d.sha256, d]))
  const curHashes = new Set(current.map((d) => d.sha256))
  const unchanged: ManifestDocument[] = []
  const rest: ManifestDocument[] = []
  for (const d of current) (prevByHash.has(d.sha256) ? unchanged : rest).push(d)
  const prevLeft = previous.filter((d) => !curHashes.has(d.sha256))
  const prevByName = new Map(prevLeft.map((d) => [d.filename, d]))
  const added: ManifestDocument[] = []
  const changed: ManifestDiff['changed'] = []
  const matched = new Set<ManifestDocument>()
  for (const d of rest) {
    const before = prevByName.get(d.filename)
    if (before) {
      changed.push({ before, after: d })
      matched.add(before)
    } else added.push(d)
  }
  return { added, removed: prevLeft.filter((d) => !matched.has(d)), changed, unchanged }
}

export const diffIsEmpty = (d: ManifestDiff) =>
  !d.added.length && !d.removed.length && !d.changed.length

// ----------------------------------------------------------------- stage timeline

export type StageState = 'completed' | 'running' | 'failed'

export interface StageRow {
  stage: string
  state: StageState
  startedAt: string | null
  durationMs: number | null
  retries: number
  llmCalls: number
  warnings: number
  summary: string[]
}

const SKIP_KEYS = new Set(['attempt', 'usage', 'model_id', 'event', 'cache_hit', 'duration_ms'])

/** Short "key value" facts from a completed-event detail, e.g. "facts 4", "supported 3". */
export function summarizeDetail(detail: Record<string, unknown>): string[] {
  const out: string[] = []
  for (const [k, v] of Object.entries(detail)) {
    if (SKIP_KEYS.has(k)) continue
    const label = k.replace(/_/g, ' ')
    if (typeof v === 'number') {
      if (v !== 0) out.push(`${label} ${v}`)
    } else if (typeof v === 'boolean') out.push(v ? label : `no ${label}`)
    else if (typeof v === 'string' && v.length <= 32) out.push(`${label} ${v.replace(/_/g, ' ')}`)
    else if (Array.isArray(v)) {
      if (v.length) out.push(`${label} ${v.length}`)
    } else if (v && typeof v === 'object') {
      for (const [k2, v2] of Object.entries(v as Record<string, unknown>)) {
        if (typeof v2 === 'number' && v2 !== 0) out.push(`${k2.replace(/_/g, ' ')} ${v2}`)
      }
    }
  }
  return out
}

/** Fold the flat event log into one row per pipeline stage (order of first appearance). */
export function buildStageRows(events: readonly RunEvent[]): StageRow[] {
  const rows = new Map<string, StageRow>()
  const get = (stage: string) => {
    let r = rows.get(stage)
    if (!r) {
      r = {
        stage,
        state: 'running',
        startedAt: null,
        durationMs: null,
        retries: 0,
        llmCalls: 0,
        warnings: 0,
        summary: [],
      }
      rows.set(stage, r)
    }
    return r
  }
  for (const e of events) {
    if (!e.stage) continue
    const r = get(e.stage)
    switch (e.event_type) {
      case 'stage_started':
        r.startedAt = e.created_at
        r.state = 'running'
        break
      case 'stage_completed':
        r.state = 'completed'
        r.durationMs = durationMs(r.startedAt, e.created_at)
        r.summary = summarizeDetail(e.detail)
        break
      case 'retry':
        r.retries += 1
        break
      case 'llm_call':
        r.llmCalls += 1
        break
      case 'warning':
        r.warnings += 1
        break
      case 'error':
        r.state = 'failed'
        r.durationMs = durationMs(r.startedAt, e.created_at)
        break
    }
  }
  return [...rows.values()]
}

// ----------------------------------------------------------------- usage

export interface UsageSummary {
  llmCalls: number
  inputTokens: number
  outputTokens: number
  cacheHits: number
  callMs: number
}

const num = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : 0)

/** Read the loosely-typed `usage` object (FR-28). Missing fields count as 0. */
export function summarizeUsage(usage: Record<string, unknown> | null | undefined): UsageSummary {
  const u = usage ?? {}
  const calls = Object.values((u.calls as Record<string, Record<string, unknown>>) ?? {})
  return {
    llmCalls: num(u.llm_calls) || calls.length,
    inputTokens: num(u.input_tokens),
    outputTokens: num(u.output_tokens),
    cacheHits: calls.filter((c) => c?.cache_hit === true).length,
    callMs: calls.reduce((a, c) => a + num(c?.duration_ms), 0),
  }
}
