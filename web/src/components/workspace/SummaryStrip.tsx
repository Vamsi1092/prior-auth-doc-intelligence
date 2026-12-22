import { FileSearch, FileWarning, Flag, ShieldAlert } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { statusMeta, TONE_CLASSES } from '@/lib/status'
import { cn } from '@/lib/utils'
import { ERROR_CODE_TEXT, WARNING_TEXT, type Completeness } from './completeness'
import { FINDING_STATUS_ORDER, type ChecklistFilter, type StatusCounts } from './model'

interface SummaryStripProps {
  counts: StatusCounts
  totalLeaves: number
  openCount: number
  reviewedCount: number
  showReview: boolean
  filter: ChecklistFilter
  onFilter: (f: ChecklistFilter) => void
  documents: { total: number; processed: number; failed: number }
  onOpenDocuments: (documentId?: string) => void
  completeness: Completeness
}

function Tile({
  active,
  onClick,
  children,
  label,
}: {
  active: boolean
  onClick: () => void
  children: React.ReactNode
  label: string
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      aria-label={label}
      className={cn(
        'hover:bg-accent/60 flex min-w-0 flex-col items-start gap-0.5 rounded-lg px-3 py-2 text-left transition-colors',
        active && 'bg-accent ring-primary/40 ring-1',
      )}
    >
      {children}
    </button>
  )
}

/** Leaf-requirement counts by effective status, open items, documents, and coverage notices. */
export function SummaryStrip({
  counts,
  totalLeaves,
  openCount,
  reviewedCount,
  showReview,
  filter,
  onFilter,
  documents,
  onOpenDocuments,
  completeness,
}: SummaryStripProps) {
  return (
    <section aria-label="Summary" className="space-y-3">
      <Card className="px-2 py-2">
        <div className="grid grid-cols-2 gap-1 sm:grid-cols-4 xl:grid-cols-[repeat(8,minmax(0,1fr))]">
          {FINDING_STATUS_ORDER.map((s) => {
            const meta = statusMeta('finding', s)
            const Icon = meta.icon
            const n = counts[s]
            return (
              <Tile
                key={s}
                active={filter === s}
                onClick={() => onFilter(filter === s ? 'all' : s)}
                label={`${meta.label}: ${n} requirements. Filter the checklist.`}
              >
                <span className="text-muted-foreground flex items-center gap-1.5 text-xs">
                  <Icon
                    className={cn('size-3.5', n > 0 && TONE_CLASSES[meta.tone].split(' ')[1])}
                    aria-hidden="true"
                  />
                  {meta.label}
                </span>
                <span
                  className={cn(
                    'tabular text-xl leading-6 font-semibold',
                    n === 0 && 'text-muted-foreground/60',
                  )}
                >
                  {n}
                </span>
              </Tile>
            )
          })}
          <Tile
            active={filter === 'open'}
            onClick={() => onFilter(filter === 'open' ? 'all' : 'open')}
            label={`Open items: ${openCount}. Filter the checklist.`}
          >
            <span className="text-muted-foreground flex items-center gap-1.5 text-xs">
              <Flag
                className={cn('size-3.5', openCount > 0 && 'text-tone-amber-fg')}
                aria-hidden="true"
              />
              Open items
            </span>
            <span className="flex items-baseline gap-1.5">
              <span
                className={cn(
                  'tabular text-xl leading-6 font-semibold',
                  openCount === 0 && 'text-muted-foreground/60',
                )}
              >
                {openCount}
              </span>
              {showReview && (
                <span className="text-muted-foreground tabular text-[11px]">
                  {reviewedCount}/{totalLeaves} reviewed
                </span>
              )}
            </span>
          </Tile>
          <button
            type="button"
            onClick={() => onOpenDocuments()}
            aria-label={`Documents: ${documents.processed} of ${documents.total} processed. Open the document viewer.`}
            className="hover:bg-accent/60 flex min-w-0 flex-col items-start gap-0.5 rounded-lg px-3 py-2 text-left transition-colors"
          >
            <span className="text-muted-foreground flex items-center gap-1.5 text-xs">
              <FileSearch className="size-3.5" aria-hidden="true" />
              Documents
            </span>
            <span className="flex items-baseline gap-1.5">
              <span className="tabular text-xl leading-6 font-semibold">
                {documents.processed}
                <span className="text-muted-foreground text-sm font-normal">
                  /{documents.total}
                </span>
              </span>
              {documents.failed > 0 && (
                <span className="text-tone-red-fg text-[11px] font-medium">
                  {documents.failed} failed
                </span>
              )}
            </span>
          </button>
        </div>
        <p className="text-muted-foreground px-3 pt-1.5 pb-0.5 text-[11px]">
          Counts cover leaf requirements by reviewed status. They describe documentation only, not
          approval likelihood.
        </p>
      </Card>

      {completeness.unreadable.length > 0 && (
        <div
          role="note"
          className="bg-tone-amber-bg text-tone-amber-fg border-tone-amber-bd flex items-start gap-3 rounded-lg border px-4 py-3 text-[13px]"
        >
          <FileWarning className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <div className="space-y-1">
            <p className="font-semibold">
              {completeness.unreadable.length === 1
                ? '1 document could not be read'
                : `${completeness.unreadable.length} documents could not be read`}
            </p>
            <ul className="space-y-0.5">
              {completeness.unreadable.map((d) => (
                <li key={`${d.documentId}-${d.filename}`}>
                  <Button
                    variant="link"
                    size="xs"
                    className="h-auto p-0 font-mono text-xs text-current underline"
                    onClick={() => onOpenDocuments(d.documentId ?? undefined)}
                  >
                    {d.filename}
                  </Button>
                  {d.errorCode && (
                    <span className="opacity-90">
                      {' '}
                      <span className="font-mono text-xs">{d.errorCode}</span>
                      {ERROR_CODE_TEXT[d.errorCode] ? ` (${ERROR_CODE_TEXT[d.errorCode]})` : ''}
                    </span>
                  )}
                </li>
              ))}
            </ul>
            <p className="opacity-90">
              Unreadable content might contain the missing evidence, so requirements that would
              otherwise be &ldquo;Not found&rdquo; or &ldquo;Insufficient&rdquo; are marked{' '}
              <strong>Needs review</strong> for a person to check (FR-19). The original status stays
              visible on each finding.
            </p>
          </div>
        </div>
      )}

      {completeness.warnings.length > 0 && (
        <div
          role="note"
          className="bg-tone-blue-bg text-tone-blue-fg border-tone-blue-bd flex items-start gap-3 rounded-lg border px-4 py-3 text-[13px]"
        >
          <ShieldAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <ul className="space-y-0.5">
            {completeness.warnings.map((w) => (
              <li key={`${w.documentId}-${w.kind}`}>
                <Button
                  variant="link"
                  size="xs"
                  className="h-auto p-0 font-mono text-xs text-current underline"
                  onClick={() => onOpenDocuments(w.documentId ?? undefined)}
                >
                  {w.filename}
                </Button>{' '}
                {WARNING_TEXT[w.kind] ?? `raised a ${w.kind.replace(/_/g, ' ')} warning.`}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}
