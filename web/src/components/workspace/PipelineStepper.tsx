import { Check, Circle, Loader2, X } from 'lucide-react'
import type { RunDetail } from '@/api'
import { cn } from '@/lib/utils'
import { pipelineSteps, type StepState } from './model'

const BAR: Record<StepState, string> = {
  done: 'bg-tone-green-fg',
  active: 'bg-primary',
  pending: 'bg-border',
  failed: 'bg-tone-red-fg',
}

function StepIcon({ state }: { state: StepState }) {
  const base = 'size-4 shrink-0'
  if (state === 'done')
    return <Check className={cn(base, 'text-tone-green-fg')} aria-hidden="true" />
  if (state === 'active')
    return (
      <Loader2
        className={cn(base, 'text-primary animate-spin motion-reduce:animate-none')}
        aria-hidden="true"
      />
    )
  if (state === 'failed') return <X className={cn(base, 'text-tone-red-fg')} aria-hidden="true" />
  return <Circle className={cn(base, 'text-muted-foreground/60')} aria-hidden="true" />
}

const STATE_TEXT: Record<StepState, string> = {
  done: 'completed',
  active: 'in progress',
  pending: 'pending',
  failed: 'failed',
}

const fmtDuration = (ms: number) =>
  ms < 950 ? `${Math.max(ms, 1)} ms` : `${(ms / 1000).toFixed(1)} s`

/**
 * Live pipeline stepper derived from the run's stage events. The run is polled by `useRun`
 * (every 2 s while queued / running / finalizing). Fixed height per step, so polling never
 * shifts the layout.
 */
export function PipelineStepper({ run }: { run: RunDetail }) {
  const steps = pipelineSteps(run)
  const active = steps.find((s) => s.state === 'active')
  const done = steps.filter((s) => s.state === 'done').length
  const summary =
    run.status === 'queued'
      ? 'Queued: waiting for the worker to pick the run up.'
      : active
        ? `${active.label}: in progress (${done} of ${steps.length} steps complete).`
        : `${done} of ${steps.length} steps complete.`

  return (
    <section aria-label="Analysis pipeline" className="px-4 pt-1 pb-4">
      <p role="status" aria-live="polite" className="sr-only">
        {summary}
      </p>
      <div className="mb-2.5 flex items-center justify-between gap-3">
        <p className="text-[13px] font-medium">
          {run.status === 'queued'
            ? 'Waiting for a worker'
            : run.status === 'finalizing'
              ? 'Creating the reviewed report'
              : 'Analysing documents'}
        </p>
        <p className="tabular text-muted-foreground text-xs">
          {done} / {steps.length} steps
        </p>
      </div>
      <ol className="grid grid-cols-2 gap-x-3 gap-y-3 sm:grid-cols-4 xl:grid-cols-8">
        {steps.map((s, i) => (
          <li key={s.stage} aria-current={s.state === 'active' ? 'step' : undefined}>
            <div
              className={cn(
                'mb-2 h-1 rounded-full',
                BAR[s.state],
                s.state === 'active' && 'animate-pulse motion-reduce:animate-none',
              )}
            />
            <div className="flex items-start gap-1.5">
              <StepIcon state={s.state} />
              <div className="min-w-0">
                <p
                  className={cn(
                    'text-xs leading-4 font-medium',
                    s.state === 'pending' && 'text-muted-foreground',
                    s.state === 'failed' && 'text-tone-red-fg',
                  )}
                >
                  <span className="text-muted-foreground tabular mr-1">{i + 1}.</span>
                  {s.label}
                  <span className="sr-only">: {STATE_TEXT[s.state]}</span>
                </p>
                <p className="text-muted-foreground mt-0.5 min-h-4 text-[11px] leading-4">
                  {[
                    s.detail ?? (s.state === 'active' ? 'Working…' : null),
                    s.durationMs !== undefined && s.state === 'done'
                      ? fmtDuration(s.durationMs)
                      : null,
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </p>
              </div>
            </div>
          </li>
        ))}
      </ol>
    </section>
  )
}
