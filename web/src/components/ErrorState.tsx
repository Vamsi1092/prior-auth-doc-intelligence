import { AlertOctagon, RotateCw, WifiOff } from 'lucide-react'
import { isApiError } from '@/api/errors'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

interface ErrorStateProps {
  error: unknown
  /** Shown above the message: what we were trying to do ("Could not load cases"). */
  title?: string
  onRetry?: () => void
  className?: string
}

/** Renders an ApiError (code + message + HTTP status) or any thrown error. Always offer retry. */
export function ErrorState({
  error,
  title = 'Something went wrong',
  onRetry,
  className,
}: ErrorStateProps) {
  const api = isApiError(error) ? error : null
  const offline = api?.isNetwork
  const Icon = offline ? WifiOff : AlertOctagon
  const message = api?.message ?? (error instanceof Error ? error.message : 'Unknown error')
  return (
    <div
      role="alert"
      className={cn(
        'flex flex-col items-center justify-center gap-3 px-6 py-12 text-center',
        className,
      )}
    >
      <div className="bg-tone-red-bg text-tone-red-fg flex size-11 items-center justify-center rounded-full">
        <Icon className="size-5" aria-hidden="true" />
      </div>
      <div className="space-y-1">
        <p className="text-sm font-semibold">{offline ? 'API unreachable' : title}</p>
        <p className="text-muted-foreground mx-auto max-w-md text-[13px]">{message}</p>
        {api && (
          <p className="text-muted-foreground font-mono text-xs">
            {api.code}
            {api.status ? ` · HTTP ${api.status}` : ''}
          </p>
        )}
      </div>
      {onRetry && (
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RotateCw /> Try again
        </Button>
      )}
    </div>
  )
}
