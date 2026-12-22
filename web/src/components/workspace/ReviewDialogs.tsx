import { Flag } from 'lucide-react'
import { ConfirmDialog, StatusBadge } from '@/components'
import type { ChecklistItem } from './model'

interface FinishReviewDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  openItems: ChecklistItem[]
  totalLeaves: number
  reviewedCount: number
  reviewer: string
  onConfirm: () => Promise<void>
}

/** FR-25: finishing a review lists every unresolved item and never implies payer acceptance. */
export function FinishReviewDialog({
  open,
  onOpenChange,
  openItems,
  totalLeaves,
  reviewedCount,
  reviewer,
  onConfirm,
}: FinishReviewDialogProps) {
  const n = openItems.length
  return (
    <ConfirmDialog
      open={open}
      onOpenChange={onOpenChange}
      title="Finish review and create the report?"
      description={
        <>
          {reviewedCount} of {totalLeaves} requirements have a reviewer action. Finishing locks the
          review and produces the reviewed report as <strong>{reviewer || 'a reviewer'}</strong>.
        </>
      }
      confirmLabel="Finish review"
      onConfirm={onConfirm}
    >
      <div className="space-y-3 text-[13px]">
        {n > 0 ? (
          <div className="bg-tone-amber-bg text-tone-amber-fg border-tone-amber-bd rounded-lg border px-3 py-2.5">
            <p className="flex items-center gap-1.5 font-semibold">
              <Flag className="size-3.5" aria-hidden="true" />
              {n} open item{n === 1 ? '' : 's'} will be listed in the report
            </p>
            <ul aria-label="Open items" className="mt-2 space-y-1.5">
              {openItems.map((i) => (
                <li key={i.key} className="flex items-start gap-2">
                  <span className="w-12 shrink-0 pt-0.5 font-mono text-xs font-semibold">
                    {i.key}
                  </span>
                  <span className="min-w-0 flex-1 leading-snug">{i.title}</span>
                  <StatusBadge kind="finding" value={i.status} compact tooltip={false} />
                </li>
              ))}
            </ul>
            <p className="mt-2 text-xs opacity-90">
              The run will finish as <strong>Reviewed with open items</strong>.
            </p>
          </div>
        ) : (
          <p className="bg-tone-green-bg text-tone-green-fg border-tone-green-bd rounded-lg border px-3 py-2.5">
            No open items. The run will finish as <strong>Reviewed</strong>.
          </p>
        )}
        <p className="text-muted-foreground text-xs">
          This records documentation status only. It does not imply that the payer will accept the
          request, and it is not a coverage or clinical decision. Review actions stay append-only.
        </p>
      </div>
    </ConfirmDialog>
  )
}

interface CancelRunDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  onConfirm: () => Promise<void>
}

export function CancelRunDialog({ open, onOpenChange, onConfirm }: CancelRunDialogProps) {
  return (
    <ConfirmDialog
      open={open}
      onOpenChange={onOpenChange}
      destructive
      title="Cancel this run?"
      description="The run stops here and no reviewed report is produced. Findings and review actions recorded so far are kept for audit, but the run becomes read-only."
      confirmLabel="Cancel run"
      cancelLabel="Keep reviewing"
      onConfirm={onConfirm}
    >
      <p className="text-muted-foreground text-xs">
        To continue the work you will need to start a new analysis run.
      </p>
    </ConfirmDialog>
  )
}
