import { AlertOctagon, CheckCircle2, Loader2, RefreshCw, TriangleAlert } from 'lucide-react'
import type { RunEvent } from '@/api'
import { cn } from '@/lib/utils'
import { buildStageRows, formatDuration, stageLabel } from './runUtils'

/** Stage timeline folded from run events: duration bars, retries, LLM calls, key counts. */
export function StageTimeline({ events }: { events: readonly RunEvent[] }) {
  const rows = buildStageRows(events)
  const max = Math.max(1, ...rows.map((r) => r.durationMs ?? 0))
  const total = rows.reduce((a, r) => a + (r.durationMs ?? 0), 0)
  if (!rows.length) {
    return <p className="text-muted-foreground text-xs">No stage events recorded.</p>
  }
  return (
    <section aria-label="Stage timeline" className="space-y-2.5">
      <div className="flex items-baseline justify-between gap-2">
        <h4 className="text-[13px] font-semibold">Stage timeline</h4>
        <span className="text-muted-foreground tabular text-xs">
          {formatDuration(total)} in stages
        </span>
      </div>
      <ol className="divide-y rounded-lg border">
        {rows.map((r) => {
          const Icon =
            r.state === 'completed' ? CheckCircle2 : r.state === 'failed' ? AlertOctagon : Loader2
          return (
            <li key={r.stage} className="px-3 py-2">
              <div className="flex items-center gap-2">
                <Icon
                  aria-hidden="true"
                  className={cn(
                    'size-4 shrink-0',
                    r.state === 'completed' && 'text-tone-green-fg',
                    r.state === 'failed' && 'text-tone-red-fg',
                    r.state === 'running' &&
                      'text-tone-blue-fg animate-spin motion-reduce:animate-none',
                  )}
                />
                <span className="flex-1 text-[13px] font-medium">
                  {stageLabel(r.stage)}
                  <span className="sr-only"> ({r.state})</span>
                </span>
                {r.retries > 0 && (
                  <span className="text-tone-amber-fg inline-flex items-center gap-1 text-xs font-medium">
                    <RefreshCw className="size-3" aria-hidden="true" />
                    {r.retries} {r.retries === 1 ? 'retry' : 'retries'}
                  </span>
                )}
                {r.warnings > 0 && (
                  <span className="text-tone-amber-fg inline-flex items-center gap-1 text-xs font-medium">
                    <TriangleAlert className="size-3" aria-hidden="true" />
                    {r.warnings} {r.warnings === 1 ? 'warning' : 'warnings'}
                  </span>
                )}
                <span className="tabular text-muted-foreground w-16 text-right text-xs">
                  {formatDuration(r.durationMs)}
                </span>
              </div>
              <div
                className="bg-muted mt-1.5 ml-6 h-1 overflow-hidden rounded-full"
                aria-hidden="true"
              >
                <div
                  className={cn(
                    'h-full rounded-full',
                    r.state === 'failed' ? 'bg-tone-red-fg' : 'bg-primary/70',
                  )}
                  style={{
                    width: `${Math.max(((r.durationMs ?? 0) / max) * 100, r.durationMs ? 3 : 0)}%`,
                  }}
                />
              </div>
              {(r.summary.length > 0 || r.llmCalls > 0) && (
                <p className="text-muted-foreground mt-1 ml-6 text-xs">
                  {[r.llmCalls > 0 && `${r.llmCalls} LLM ${r.llmCalls === 1 ? 'call' : 'calls'}`]
                    .concat(r.summary)
                    .filter(Boolean)
                    .join(' · ')}
                </p>
              )}
            </li>
          )
        })}
      </ol>
    </section>
  )
}
