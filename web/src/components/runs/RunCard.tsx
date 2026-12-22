import { useState } from 'react'
import { ChevronDown, ExternalLink, FileText, FlaskConical, Sparkles } from 'lucide-react'
import { Link } from 'react-router'
import type { RunDetail, RunSummary } from '@/api'
import { CopyableId } from '@/components/CopyableId'
import { ErrorState } from '@/components/ErrorState'
import { StatusBadge } from '@/components/StatusBadge'
import { Timestamp } from '@/components/Timestamp'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { ManifestPanel } from './ManifestPanel'
import { StageTimeline } from './StageTimeline'
import { UsagePanel } from './UsagePanel'
import { diffManifests, durationMs, formatDuration } from './runUtils'

function Meta({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-muted-foreground text-xs">{label}</dt>
      <dd className="mt-0.5 text-[13px] font-medium">{children}</dd>
    </div>
  )
}

interface RunCardProps {
  run: RunSummary
  /** 1-based position, oldest = 1. */
  number: number
  detail?: RunDetail
  detailLoading: boolean
  detailError?: unknown
  onRetry: () => void
  /** The previous (older) run's detail, for the manifest diff. */
  previous?: RunDetail
  /** Whether the previous run exists (its detail may still be loading). */
  hasPrevious: boolean
  defaultOpen: boolean
}

/** One immutable run in the history timeline (FR-23). */
export function RunCard({
  run,
  number,
  detail,
  detailLoading,
  detailError,
  onRetry,
  previous,
  hasPrevious,
  defaultOpen,
}: RunCardProps) {
  const [open, setOpen] = useState(defaultOpen)
  const panelId = `run-${run.id}-details`
  const wall = durationMs(run.started_at, run.completed_at)
  const diff =
    detail && hasPrevious && previous
      ? diffManifests(detail.manifest ?? [], previous.manifest ?? [])
      : undefined
  const ModeIcon = run.execution_mode === 'llm' ? Sparkles : FlaskConical

  return (
    <Card id={`run-${run.id}`} className="scroll-mt-20" data-testid="run-card">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-5 py-3.5">
        <h3 className="text-sm font-semibold">Run #{number}</h3>
        <CopyableId value={run.id} chars={8} label="run ID" />
        <StatusBadge kind="run" value={run.status} />
        <StatusBadge kind="review" value={run.review_status} />
        <span className="text-muted-foreground text-xs">
          <Timestamp value={run.created_at} />
        </span>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <Button asChild variant="outline" size="sm">
            <Link to={`/cases/${run.case_id}?run=${run.id}`}>
              <ExternalLink /> Open in workspace
            </Link>
          </Button>
          <Button asChild variant="outline" size="sm">
            <Link to={`/runs/${run.id}/report`}>
              <FileText /> Open report
            </Link>
          </Button>
          <Button
            variant="ghost"
            size="icon"
            className="size-8"
            aria-expanded={open}
            aria-controls={panelId}
            aria-label={open ? `Collapse run ${number}` : `Expand run ${number}`}
            onClick={() => setOpen((o) => !o)}
          >
            <ChevronDown className={cn('transition-transform', open && 'rotate-180')} />
          </Button>
        </div>
      </div>

      <div id={panelId} hidden={!open}>
        {open && (
          <div className="space-y-5 border-t px-5 py-4">
            <dl className="grid grid-cols-[repeat(auto-fill,minmax(8rem,1fr))] gap-x-6 gap-y-3">
              <Meta label="Started">
                <Timestamp value={run.started_at} className="tabular" />
              </Meta>
              <Meta label="Completed">
                <Timestamp value={run.completed_at} className="tabular" />
              </Meta>
              <Meta label="Duration">
                <span className="tabular">{formatDuration(wall)}</span>
              </Meta>
              <Meta label="Execution mode">
                <span className="inline-flex items-center gap-1.5">
                  <ModeIcon
                    className={cn(
                      'size-3.5',
                      run.execution_mode === 'llm' ? 'text-tone-violet-fg' : 'text-tone-blue-fg',
                    )}
                    aria-hidden="true"
                  />
                  {run.execution_mode === 'llm' ? 'LLM' : 'Demo (offline)'}
                </span>
              </Meta>
              <Meta label="Model">
                {detail ? (
                  <span className="font-mono text-xs">{detail.model_id ?? '—'}</span>
                ) : (
                  <Skeleton className="h-4 w-24" />
                )}
              </Meta>
              <Meta label="Pipeline version">
                {detail ? (
                  <span className="font-mono text-xs">v{detail.pipeline_version}</span>
                ) : (
                  <Skeleton className="h-4 w-10" />
                )}
              </Meta>
              <Meta label="Config hash">
                {detail ? (
                  <CopyableId value={detail.config_hash} chars={10} label="config hash" />
                ) : (
                  <Skeleton className="h-4 w-24" />
                )}
              </Meta>
              {detail?.prompt_version && (
                <Meta label="Prompt version">
                  <span className="font-mono text-xs">{detail.prompt_version}</span>
                </Meta>
              )}
              {run.stage && run.status !== 'completed' && (
                <Meta label="Current stage">
                  <span className="font-mono text-xs">{run.stage}</span>
                </Meta>
              )}
            </dl>

            {(run.error_code || detail?.error_detail) && (
              <div
                role="alert"
                className="bg-tone-red-bg text-tone-red-fg border-tone-red-bd rounded-lg border px-3.5 py-2.5 text-[13px]"
              >
                <p className="font-semibold">
                  Run failed
                  {run.error_code && (
                    <span className="ml-2 font-mono text-xs">{run.error_code}</span>
                  )}
                </p>
                {detail?.error_detail && <p className="mt-1 break-words">{detail.error_detail}</p>}
              </div>
            )}

            {detailLoading ? (
              <div
                role="status"
                aria-label="Loading run details"
                className="grid gap-5 lg:grid-cols-2"
              >
                <Skeleton className="h-40" />
                <Skeleton className="h-40" />
              </div>
            ) : detailError || !detail ? (
              <ErrorState
                error={detailError}
                title="Could not load run details"
                onRetry={onRetry}
                className="py-6"
              />
            ) : (
              <>
                <div className="grid gap-5 lg:grid-cols-2">
                  <ManifestPanel
                    manifest={detail.manifest ?? []}
                    diff={diff}
                    isFirst={!hasPrevious}
                  />
                  <StageTimeline events={detail.stages ?? []} />
                </div>
                <UsagePanel usage={detail.usage} />
              </>
            )}
          </div>
        )}
      </div>
    </Card>
  )
}
