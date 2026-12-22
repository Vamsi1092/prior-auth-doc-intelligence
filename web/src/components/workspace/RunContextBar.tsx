import {
  Ban,
  CheckCheck,
  CircleAlert,
  FileText,
  Info,
  Loader2,
  UserRound,
  XCircle,
} from 'lucide-react'
import { Link } from 'react-router'
import type { RunDetail, RunSummary } from '@/api'
import { CopyableId, StatusBadge, Timestamp } from '@/components'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { statusMeta } from '@/lib/status'
import { PipelineStepper } from './PipelineStepper'
import { stageLabel } from './model'

const RUN_TIME = new Intl.DateTimeFormat('en', {
  month: 'short',
  day: '2-digit',
  hour: 'numeric',
  minute: '2-digit',
})
const runOptionLabel = (r: RunSummary) =>
  `${RUN_TIME.format(new Date(r.created_at))} · ${statusMeta('run', r.status).label}`

/** What a stable error code means for the person looking at the screen. */
const ERROR_HINTS: Record<string, string> = {
  SCOPE_UNSUPPORTED:
    'The selected pathway is outside the supported scope of the policy, so no analysis was run.',
  POLICY_UNCONFIRMED:
    'The policy version has not been confirmed by a human. Confirm it on the Policies page, then start a new analysis.',
  NO_READABLE_DOCUMENTS:
    'None of the uploaded documents could be read. Upload a text-based PDF or .txt file and start a new analysis.',
  LIMIT_EXCEEDED: 'The case exceeds the document or size limits.',
  PROVIDER_UNAVAILABLE: 'The extraction provider could not be reached. Try again shortly.',
  EXTRACTION_INVALID: 'The extraction output could not be validated.',
}

interface RunContextBarProps {
  runs: RunSummary[]
  selectedRunId: string | undefined
  latestRunId: string | undefined
  onSelectRun: (id: string) => void
  run: RunDetail | undefined
  reviewer: string
  onReviewerChange: (v: string) => void
  reviewerInvalid: boolean
  awaitingReview: boolean
  /** Set while an accepted finalize/cancel is still being processed. */
  busy: 'finalize' | 'cancel' | null
  progress?: { reviewed: number; total: number; open: number }
  onFinish: () => void
  onCancel: () => void
  onGoToLatest: () => void
}

/** Run selector, status chips, mode/model, timestamps, live pipeline and run-level actions. */
export function RunContextBar({
  runs,
  selectedRunId,
  latestRunId,
  onSelectRun,
  run,
  reviewer,
  onReviewerChange,
  reviewerInvalid,
  awaitingReview,
  busy,
  progress,
  onFinish,
  onCancel,
  onGoToLatest,
}: RunContextBarProps) {
  const active = run && ['queued', 'running', 'finalizing'].includes(run.status)
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3 px-4 py-3">
        <div className="flex items-center gap-2">
          <Label htmlFor="run-select" className="text-muted-foreground text-xs">
            Run
          </Label>
          <Select value={selectedRunId} onValueChange={onSelectRun}>
            <SelectTrigger id="run-select" className="h-8 w-[18rem] text-[13px]">
              <SelectValue placeholder="Select a run">
                {runs.find((r) => r.id === selectedRunId)
                  ? runOptionLabel(runs.find((r) => r.id === selectedRunId)!)
                  : null}
              </SelectValue>
            </SelectTrigger>
            <SelectContent>
              {runs.map((r, i) => (
                <SelectItem key={r.id} value={r.id}>
                  {runOptionLabel(r)}
                  {i === 0 ? ' (latest)' : ''}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        {run && (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge kind="run" value={run.status} />
              <StatusBadge kind="review" value={run.review_status} />
            </div>
            <dl className="text-muted-foreground flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
              <div className="flex items-center gap-1.5">
                <dt className="sr-only">Mode and model</dt>
                <dd>
                  <span className="text-foreground font-medium capitalize">
                    {run.execution_mode}
                  </span>
                  {run.model_id ? <span className="font-mono"> · {run.model_id}</span> : null}
                </dd>
              </div>
              <div className="flex items-center gap-1">
                <dt>Started</dt>
                <dd>
                  <Timestamp value={run.started_at ?? run.created_at} className="tabular" />
                </dd>
              </div>
              {run.completed_at && (
                <div className="flex items-center gap-1">
                  <dt>Completed</dt>
                  <dd>
                    <Timestamp value={run.completed_at} className="tabular" />
                  </dd>
                </div>
              )}
              <div className="flex items-center gap-1">
                <dt>Run ID</dt>
                <dd>
                  <CopyableId value={run.id} label="run ID" />
                </dd>
              </div>
            </dl>
          </>
        )}

        {run?.status === 'completed' && (
          <Button size="sm" asChild className="ml-auto">
            <Link to={`/runs/${run.id}/report`}>
              <FileText /> Open report
            </Link>
          </Button>
        )}
      </div>

      {awaitingReview && (
        <div className="bg-muted/40 flex flex-wrap items-center gap-x-4 gap-y-2 border-t px-4 py-2.5">
          <div className="flex items-center gap-1.5">
            <UserRound className="text-muted-foreground size-3.5" aria-hidden="true" />
            <Label
              htmlFor="reviewer-ref"
              className="text-muted-foreground text-xs whitespace-nowrap"
            >
              Reviewing as
            </Label>
            <Input
              id="reviewer-ref"
              value={reviewer}
              maxLength={100}
              onChange={(e) => onReviewerChange(e.target.value)}
              aria-invalid={reviewerInvalid || undefined}
              aria-describedby={reviewerInvalid ? 'reviewer-error' : undefined}
              className="h-8 w-44 font-mono text-xs"
              autoComplete="off"
            />
            {reviewerInvalid && (
              <span id="reviewer-error" role="alert" className="text-destructive text-xs">
                Required
              </span>
            )}
          </div>
          {progress && (
            <p className="text-muted-foreground tabular text-xs" aria-live="polite">
              <span className="text-foreground font-medium">
                {progress.reviewed} of {progress.total}
              </span>{' '}
              requirements reviewed ·{' '}
              <span className="text-foreground font-medium">{progress.open}</span> open item
              {progress.open === 1 ? '' : 's'}
            </p>
          )}
          <div className="ml-auto flex items-center gap-2">
            <Button variant="outline" size="sm" onClick={onCancel} disabled={!!busy}>
              {busy === 'cancel' ? <Loader2 className="animate-spin" /> : <Ban />}
              {busy === 'cancel' ? 'Cancelling…' : 'Cancel run'}
            </Button>
            <Button size="sm" onClick={onFinish} disabled={!!busy}>
              {busy === 'finalize' ? <Loader2 className="animate-spin" /> : <CheckCheck />}
              {busy === 'finalize' ? 'Finishing…' : 'Finish review'}
            </Button>
          </div>
        </div>
      )}

      {selectedRunId && latestRunId && selectedRunId !== latestRunId && (
        <div className="bg-muted/60 text-muted-foreground flex flex-wrap items-center gap-2 border-t px-4 py-2 text-xs">
          <Info className="size-3.5" aria-hidden="true" />
          You are viewing an earlier run. Findings of earlier runs never change; new evidence needs
          a new run.
          <Button variant="link" size="xs" className="h-auto p-0" onClick={onGoToLatest}>
            Go to the latest run
          </Button>
        </div>
      )}

      {run && active && (
        <div className="border-t pt-3">
          <PipelineStepper run={run} />
        </div>
      )}

      {run?.status === 'failed' && (
        <div
          role="alert"
          className="bg-tone-red-bg text-tone-red-fg border-tone-red-bd flex items-start gap-3 border-t px-4 py-3"
        >
          <XCircle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <div className="min-w-0 space-y-1 text-[13px]">
            <p className="font-semibold">
              Run failed{run.stage ? ` at "${stageLabel(run.stage)}"` : ''}
            </p>
            <p>
              <span className="font-mono text-xs font-medium">{run.error_code ?? 'UNKNOWN'}</span>
              {run.error_detail ? <span>: {run.error_detail}</span> : null}
            </p>
            {run.error_code && ERROR_HINTS[run.error_code] && (
              <p className="opacity-90">{ERROR_HINTS[run.error_code]}</p>
            )}
            <p className="opacity-90">
              Earlier runs are unaffected. Fix the cause and start a new analysis.
            </p>
          </div>
        </div>
      )}

      {run?.status === 'cancelled' && (
        <div
          role="status"
          className="bg-tone-slate-bg text-tone-slate-fg border-tone-slate-bd flex items-start gap-3 border-t px-4 py-3"
        >
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <div className="space-y-0.5 text-[13px]">
            <p className="font-semibold">This run was cancelled</p>
            <p>
              The view is read-only: no further review actions can be recorded and no reviewed
              report was produced. Start a new analysis to continue.
            </p>
          </div>
        </div>
      )}
    </Card>
  )
}
