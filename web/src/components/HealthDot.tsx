import { useHealth } from '@/api/hooks'
import { cn } from '@/lib/utils'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

/** API + database health indicator: dot + text ("API online", "Database down", "API offline"). */
export function HealthDot({ className }: { className?: string }) {
  const { data, isError, isLoading } = useHealth()
  const state = isLoading
    ? { text: 'Checking…', dot: 'bg-muted-foreground', detail: 'Checking API health' }
    : isError || !data
      ? { text: 'API offline', dot: 'bg-red-500', detail: 'The API did not respond.' }
      : data.status === 'ok'
        ? {
            text: 'API online',
            dot: 'bg-emerald-500',
            detail: `API v${data.version} · database ok`,
          }
        : {
            text: 'Database down',
            dot: 'bg-amber-500',
            detail: 'API is up but the database is unavailable.',
          }
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          role="status"
          className={cn(
            'text-muted-foreground inline-flex items-center gap-1.5 text-xs',
            className,
          )}
        >
          <span aria-hidden="true" className={cn('size-2 rounded-full', state.dot)} />
          {state.text}
        </span>
      </TooltipTrigger>
      <TooltipContent>{state.detail}</TooltipContent>
    </Tooltip>
  )
}
