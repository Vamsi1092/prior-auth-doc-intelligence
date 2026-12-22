import { FileMinus2, FilePlus2, FileText, Replace } from 'lucide-react'
import type { ManifestDocument } from '@/api'
import { CopyableId } from '@/components/CopyableId'
import { StatusBadge } from '@/components/StatusBadge'
import { cn } from '@/lib/utils'
import { diffIsEmpty, type ManifestDiff } from './runUtils'

const TONE_TEXT: Record<string, string> = {
  green: 'text-tone-green-fg',
  amber: 'text-tone-amber-fg',
  red: 'text-tone-red-fg',
  '': 'text-muted-foreground',
}

type Marker = 'added' | 'changed' | 'same'

const MARKER: Record<Exclude<Marker, 'same'>, { label: string; cls: string }> = {
  added: { label: 'Added', cls: 'bg-tone-green-bg text-tone-green-fg border-tone-green-bd' },
  changed: { label: 'Changed', cls: 'bg-tone-amber-bg text-tone-amber-fg border-tone-amber-bd' },
}

function DiffSummary({ diff }: { diff: ManifestDiff }) {
  if (diffIsEmpty(diff)) {
    return (
      <p className="text-muted-foreground text-xs">
        Identical inputs to the previous run ({diff.unchanged.length} documents).
      </p>
    )
  }
  const parts = [
    diff.added.length && { Icon: FilePlus2, text: `${diff.added.length} added`, tone: 'green' },
    diff.changed.length && {
      Icon: Replace,
      text: `${diff.changed.length} changed`,
      tone: 'amber',
    },
    diff.removed.length && {
      Icon: FileMinus2,
      text: `${diff.removed.length} removed`,
      tone: 'red',
    },
    diff.unchanged.length && {
      Icon: FileText,
      text: `${diff.unchanged.length} unchanged`,
      tone: '',
    },
  ].filter(Boolean) as { Icon: typeof FileText; text: string; tone: string }[]
  return (
    <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs" data-testid="manifest-diff">
      <span className="text-muted-foreground">Since previous run:</span>
      {parts.map(({ Icon, text, tone }) => (
        <span
          key={text}
          className={cn('inline-flex items-center gap-1 font-medium', TONE_TEXT[tone])}
        >
          <Icon className="size-3.5" aria-hidden="true" />
          {text}
        </span>
      ))}
    </p>
  )
}

/**
 * The run's immutable input manifest (documents + content hashes). When `previous` is given,
 * each row is marked added / changed and removed documents are listed (FR-23).
 */
export function ManifestPanel({
  manifest,
  diff,
  isFirst = false,
}: {
  manifest: readonly ManifestDocument[]
  /** Diff against the previous run; undefined for the first run. */
  diff?: ManifestDiff
  /** No earlier run exists. */
  isFirst?: boolean
}) {
  const added = new Set(diff?.added.map((d) => d.document_id))
  const changed = new Set(diff?.changed.map((c) => c.after.document_id))
  const markerOf = (d: ManifestDocument): Marker =>
    added.has(d.document_id) ? 'added' : changed.has(d.document_id) ? 'changed' : 'same'
  const ordered = [...manifest].sort((a, b) => a.ordinal - b.ordinal)

  return (
    <section aria-label="Input manifest" className="space-y-2.5">
      <div className="flex items-baseline justify-between gap-2">
        <h4 className="text-[13px] font-semibold">Input manifest</h4>
        <span className="text-muted-foreground tabular text-xs">{manifest.length} documents</span>
      </div>
      {diff ? (
        <DiffSummary diff={diff} />
      ) : isFirst ? (
        <p className="text-muted-foreground text-xs">First run: initial inputs.</p>
      ) : null}
      <ul className="divide-y rounded-lg border">
        {ordered.map((d) => {
          const m = markerOf(d)
          return (
            <li
              key={d.document_id}
              className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2"
            >
              <span className="flex min-w-0 flex-1 items-center gap-2">
                <FileText className="text-muted-foreground size-4 shrink-0" aria-hidden="true" />
                <span className="truncate text-[13px] font-medium" title={d.filename}>
                  {d.filename}
                </span>
                {m !== 'same' && (
                  <span
                    className={cn(
                      'rounded border px-1.5 py-px text-[11px] font-semibold',
                      MARKER[m].cls,
                    )}
                  >
                    {MARKER[m].label}
                  </span>
                )}
              </span>
              <StatusBadge kind="processing" value={d.processing_status} compact />
              <CopyableId value={d.sha256} chars={10} label="document SHA-256" />
              {d.error_code && (
                <span className="text-tone-red-fg w-full pl-6 font-mono text-xs">
                  {d.error_code}
                </span>
              )}
            </li>
          )
        })}
        {diff?.removed.map((d) => (
          <li
            key={d.document_id}
            className="text-muted-foreground flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2"
          >
            <span className="flex min-w-0 flex-1 items-center gap-2">
              <FileMinus2 className="size-4 shrink-0" aria-hidden="true" />
              <span className="truncate text-[13px] line-through" title={d.filename}>
                {d.filename}
              </span>
              <span className="bg-tone-red-bg text-tone-red-fg border-tone-red-bd rounded border px-1.5 py-px text-[11px] font-semibold">
                Removed
              </span>
            </span>
            <CopyableId value={d.sha256} chars={10} label="document SHA-256" />
          </li>
        ))}
      </ul>
    </section>
  )
}
