import { Check } from 'lucide-react'
import { cn } from '@/lib/utils'

export interface StepDef {
  id: string
  title: string
  hint: string
}

interface StepperProps {
  steps: StepDef[]
  /** Zero-based current step. */
  current: number
  /** Highest step the user may jump back/forward to (completed steps + current). */
  maxReachable: number
  onSelect: (index: number) => void
}

/** Horizontal progress stepper: completed steps are buttons you can return to. */
export function Stepper({ steps, current, maxReachable, onSelect }: StepperProps) {
  return (
    <nav aria-label="Intake progress" className="mb-6">
      <ol className="flex items-stretch gap-2">
        {steps.map((step, i) => {
          const done = i < current
          const active = i === current
          const reachable = i <= maxReachable && !active
          const body = (
            <>
              <span
                aria-hidden="true"
                className={cn(
                  'flex size-7 shrink-0 items-center justify-center rounded-full border text-xs font-semibold tabular',
                  done && 'bg-primary text-primary-foreground border-primary',
                  active && 'border-primary text-primary bg-accent',
                  !done && !active && 'text-muted-foreground bg-card',
                )}
              >
                {done ? <Check className="size-3.5" /> : i + 1}
              </span>
              <span className="min-w-0 text-left">
                <span
                  className={cn(
                    'block truncate text-[13px] font-semibold',
                    !active && !done && 'text-muted-foreground',
                  )}
                >
                  {step.title}
                </span>
                <span className="text-muted-foreground hidden truncate text-xs sm:block">
                  {step.hint}
                </span>
              </span>
            </>
          )
          const cls = cn(
            'flex min-w-0 flex-1 items-center gap-3 rounded-lg border px-3 py-2.5 transition-colors',
            active ? 'bg-card border-primary/50 shadow-xs' : 'bg-card/60',
            reachable && 'hover:bg-accent/60 cursor-pointer',
          )
          return (
            <li key={step.id} className="flex min-w-0 flex-1">
              {reachable ? (
                <button type="button" className={cls} onClick={() => onSelect(i)}>
                  <span className="sr-only">{done ? 'Completed step: ' : 'Go to step: '}</span>
                  {body}
                </button>
              ) : (
                <div className={cls} aria-current={active ? 'step' : undefined}>
                  {body}
                </div>
              )}
            </li>
          )
        })}
      </ol>
      <p className="sr-only" aria-live="polite">
        Step {current + 1} of {steps.length}: {steps[current]?.title}
      </p>
    </nav>
  )
}
