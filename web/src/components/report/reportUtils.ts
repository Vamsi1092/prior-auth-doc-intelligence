import type { ReportKind, ReportSnapshot } from '@/api'

export type ViewKind = 'draft' | 'original' | 'reviewed'

export interface ReportOption {
  /** Stable id used in the URL: `draft`, `original-0`, `reviewed-3`. */
  id: string
  view: ViewKind
  cutoff: number | undefined
  label: string
  description: string
  /** Stored snapshot creation time (undefined for the live draft). */
  createdAt?: string
}

/** Query params for the report endpoints for a given option. */
export function optionParams(o: ReportOption): { kind?: ReportKind; cutoff?: number } {
  return o.view === 'draft' ? {} : { kind: o.view, cutoff: o.cutoff }
}

/**
 * The reports a reviewer can look at: every stored (kind, cutoff) pair, newest reviewed first,
 * plus a live draft when no reviewed snapshot exists yet (FR-27).
 */
export function buildOptions(snapshots: readonly ReportSnapshot[]): ReportOption[] {
  const seen = new Map<string, ReportOption>()
  for (const s of snapshots) {
    const id = `${s.kind}-${s.review_cutoff_seq}`
    if (seen.has(id)) continue
    seen.set(id, {
      id,
      view: s.kind,
      cutoff: s.review_cutoff_seq,
      createdAt: s.created_at,
      label:
        s.kind === 'reviewed'
          ? `Reviewed · cutoff seq ${s.review_cutoff_seq}`
          : `Original · machine findings`,
      description:
        s.kind === 'reviewed'
          ? 'Final report including review actions up to the cutoff.'
          : 'Machine findings exactly as produced, before any review.',
    })
  }
  const all = [...seen.values()]
  const reviewed = all
    .filter((o) => o.view === 'reviewed')
    .sort((a, b) => (b.cutoff ?? 0) - (a.cutoff ?? 0))
  const original = all.filter((o) => o.view === 'original')
  const draft: ReportOption[] = reviewed.length
    ? []
    : [
        {
          id: 'draft',
          view: 'draft',
          cutoff: undefined,
          label: 'Draft · live, not finalized',
          description: 'Rendered on request from the review actions so far; not stored.',
        },
      ]
  return [...reviewed, ...draft, ...original]
}

export const hasReviewed = (snapshots: readonly ReportSnapshot[]) =>
  snapshots.some((s) => s.kind === 'reviewed')

export function findSnapshot(
  snapshots: readonly ReportSnapshot[],
  o: ReportOption | undefined,
  format: 'json' | 'html',
) {
  if (!o || o.view === 'draft') return undefined
  return snapshots.find(
    (s) => s.kind === o.view && s.review_cutoff_seq === o.cutoff && s.format === format,
  )
}
