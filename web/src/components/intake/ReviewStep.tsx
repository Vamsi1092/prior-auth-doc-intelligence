import { AlertTriangle, CheckCircle2, FolderOpen } from 'lucide-react'
import type { CaseOut, PolicyVersionSummary } from '@/api'
import { StatusBadge } from '@/components/StatusBadge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { lateralityLabel, pathwayLabel, procedureLabel } from '@/lib/labels'
import { TONE_CLASSES } from '@/lib/status'
import { cn } from '@/lib/utils'
import { isFailedOutcome, type UploadItem } from './model'

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0 space-y-1">
      <dt className="text-muted-foreground text-xs">{label}</dt>
      <dd className="text-[13px] font-medium break-words">{children}</dd>
    </div>
  )
}

export function ReviewStep({
  created,
  policy,
  items,
}: {
  created: CaseOut
  policy: PolicyVersionSummary | undefined
  items: UploadItem[]
}) {
  const done = items.filter((i) => i.state === 'done' && i.outcome)
  const processed = done.filter(
    (i) => i.outcome!.outcome === 'accepted' && i.outcome!.processing_status === 'processed',
  ).length
  const failed = done.filter((i) => isFailedOutcome(i.outcome!)).length
  const duplicates = done.filter((i) => i.outcome!.outcome === 'duplicate').length
  const outOfScope = created.scope_status !== 'supported'

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex-row items-start justify-between gap-3">
          <div className="space-y-1">
            <CardTitle className="flex items-center gap-2 text-base">
              <CheckCircle2 className="text-tone-green-fg size-4" aria-hidden="true" />
              Case created
            </CardTitle>
            <CardDescription>
              Check the summary, then start the analysis or open the workspace.
            </CardDescription>
          </div>
          <StatusBadge kind="scope" value={created.scope_status} />
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-4 md:grid-cols-3">
            <Row label="Synthetic patient reference">
              <span className="font-mono text-xs">{created.synthetic_patient_ref}</span>
            </Row>
            <Row label="Procedure">{procedureLabel(created.procedure)}</Row>
            <Row label="Order laterality">{lateralityLabel(created.laterality)}</Row>
            <Row label="Request date">
              <span className="tabular">{created.request_date}</span>
            </Row>
            <Row label="Pathway">{pathwayLabel(created.selected_pathway)}</Row>
            <Row label="Policy version">
              {policy ? (
                <span>
                  <span className="font-mono text-xs">{policy.policy_number}</span> v
                  {policy.version}
                  <span className="text-muted-foreground block text-xs font-normal">
                    {policy.payer}
                  </span>
                </span>
              ) : (
                '—'
              )}
            </Row>
          </dl>
          <div className="mt-5 flex flex-wrap items-center gap-x-6 gap-y-2 border-t pt-4 text-[13px]">
            <span className="text-muted-foreground flex items-center gap-1.5">
              <FolderOpen className="size-4" aria-hidden="true" /> Documents
            </span>
            <span className="tabular">
              <strong>{processed}</strong> processed
            </span>
            <span className={cn('tabular', failed > 0 && 'text-tone-red-fg font-medium')}>
              <strong>{failed}</strong> failed
            </span>
            {duplicates > 0 && (
              <span className="tabular">
                <strong>{duplicates}</strong> duplicate
              </span>
            )}
          </div>
        </CardContent>
      </Card>

      {outOfScope && (
        <div
          role="alert"
          className={cn('flex gap-3 rounded-lg border p-3.5 text-[13px]', TONE_CLASSES.orange)}
        >
          <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <div className="space-y-0.5">
            <p className="font-semibold">Analysis is blocked for this case</p>
            <p>
              The selected pathway is outside the supported scope, so a run would stop with
              SCOPE_UNSUPPORTED. You can open the workspace to see the case and its documents.
            </p>
          </div>
        </div>
      )}
      {!outOfScope && processed === 0 && (
        <div
          role="status"
          className={cn('flex gap-3 rounded-lg border p-3.5 text-[13px]', TONE_CLASSES.amber)}
        >
          <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <p>
            No document was processed. An analysis now would find no evidence; go back and add
            readable files first, or continue if that is intended.
          </p>
        </div>
      )}
      {!outOfScope && failed > 0 && processed > 0 && (
        <div
          role="status"
          className={cn('flex gap-3 rounded-lg border p-3.5 text-[13px]', TONE_CLASSES.amber)}
        >
          <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <p>
            {failed} unreadable {failed === 1 ? 'file' : 'files'}: missing evidence becomes
            &quot;Needs review&quot; and the report names {failed === 1 ? 'it' : 'them'}.
          </p>
        </div>
      )}
    </div>
  )
}
