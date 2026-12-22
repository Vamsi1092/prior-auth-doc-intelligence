import { FileClock, FileLock2, Info } from 'lucide-react'
import { Link } from 'react-router'
import { cn } from '@/lib/utils'
import type { ViewKind } from './reportUtils'

interface Props {
  view: ViewKind
  caseId?: string
  runId: string
  /** Run still needs review/finalization. */
  awaitingFinalization: boolean
}

/** States clearly whether the report on screen is final (FR-27). */
export function DraftBanner({ view, caseId, runId, awaitingFinalization }: Props) {
  if (view === 'reviewed') {
    return (
      <div
        role="status"
        data-testid="report-banner-final"
        className="bg-tone-green-bg text-tone-green-fg border-tone-green-bd flex items-start gap-3 rounded-lg border px-4 py-3 text-[13px]"
      >
        <FileLock2 className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <p>
          <span className="font-semibold">Finalized report.</span> A stored, immutable snapshot of
          the human review. Reviewed means a person checked the documentation findings; it does not
          imply payer acceptance.
        </p>
      </div>
    )
  }
  if (view === 'original') {
    return (
      <div
        role="status"
        data-testid="report-banner-original"
        className="bg-tone-blue-bg text-tone-blue-fg border-tone-blue-bd flex items-start gap-3 rounded-lg border px-4 py-3 text-[13px]"
      >
        <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <p>
          <span className="font-semibold">Original machine findings.</span> Shown exactly as
          produced, before any reviewer action. This is not a reviewed report.
        </p>
      </div>
    )
  }
  return (
    <div
      role="status"
      data-testid="report-banner-draft"
      className={cn(
        'bg-tone-amber-bg text-tone-amber-fg border-tone-amber-bd flex items-start gap-3 rounded-lg border px-4 py-3 text-[13px]',
      )}
    >
      <FileClock className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <p>
        <span className="font-semibold">Draft: not yet finalized.</span> No reviewed snapshot exists
        for this run. This view is rendered live and may change as review actions are recorded.{' '}
        {awaitingFinalization && caseId ? (
          <Link to={`/cases/${caseId}?run=${runId}`} className="font-medium underline">
            Continue the review in the workspace
          </Link>
        ) : (
          'It becomes final when a reviewer finalizes the run.'
        )}
      </p>
    </div>
  )
}
