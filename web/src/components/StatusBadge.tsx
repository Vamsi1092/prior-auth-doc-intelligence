import { cn } from '@/lib/utils'
import { statusMeta, TONE_CLASSES, type StatusKind } from '@/lib/status'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

interface StatusBadgeProps {
  kind: StatusKind
  value: string | null | undefined
  /** Replace the default label (e.g. "No run"). Icon and tone are kept. */
  label?: string
  /** Icon-only is never allowed: the label is always rendered. `compact` just tightens padding. */
  compact?: boolean
  /** Show the plain-language meaning in a tooltip (default true). */
  tooltip?: boolean
  className?: string
}

/**
 * The single way to display any status (finding, run, review, processing, policy, scope,
 * marker, upload). Icon + text + tone; colour is never the only signal.
 *
 *   <StatusBadge kind="finding" value="supported" />
 *   <StatusBadge kind="run" value={run.status} />
 */
export function StatusBadge({
  kind,
  value,
  label,
  compact,
  tooltip = true,
  className,
}: StatusBadgeProps) {
  const meta = statusMeta(kind, value)
  const Icon = meta.icon
  const chip = (
    <span
      data-status-kind={kind}
      data-status-value={value ?? ''}
      className={cn(
        'inline-flex w-fit shrink-0 items-center gap-1.5 rounded-md border text-xs font-medium whitespace-nowrap',
        compact ? 'px-1.5 py-0.5' : 'px-2 py-0.5',
        TONE_CLASSES[meta.tone],
        className,
      )}
    >
      <Icon
        aria-hidden="true"
        className={cn('size-3.5 shrink-0', meta.spin && 'animate-spin motion-reduce:animate-none')}
      />
      {label ?? meta.label}
    </span>
  )
  if (!tooltip || !meta.description) return chip
  return (
    <Tooltip>
      <TooltipTrigger asChild>{chip}</TooltipTrigger>
      <TooltipContent>{meta.description}</TooltipContent>
    </Tooltip>
  )
}
