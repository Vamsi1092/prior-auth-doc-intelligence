import { formatAbsolute, formatRelative } from '@/lib/time'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

interface TimestampProps {
  /** ISO 8601 string from the API (UTC). */
  value: string | null | undefined
  className?: string
}

/** Relative time ("3 hours ago") with the absolute local time in a tooltip and <time datetime>. */
export function Timestamp({ value, className }: TimestampProps) {
  if (!value) return <span className="text-muted-foreground">—</span>
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <time dateTime={value} className={className ?? 'tabular text-muted-foreground'}>
          {formatRelative(value)}
        </time>
      </TooltipTrigger>
      <TooltipContent>{formatAbsolute(value)}</TooltipContent>
    </Tooltip>
  )
}
