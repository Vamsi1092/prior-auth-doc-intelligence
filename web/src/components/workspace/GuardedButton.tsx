import * as React from 'react'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'

type ButtonProps = React.ComponentProps<typeof Button>

interface GuardedButtonProps extends ButtonProps {
  /** When set the button is inert (aria-disabled) and this explanation shows on hover/focus. */
  blockedReason?: string | null
}

/**
 * A button that stays focusable while blocked, so keyboard and screen-reader users can learn
 * WHY an action is unavailable (a native `disabled` button cannot show a tooltip).
 */
export function GuardedButton({
  blockedReason,
  onClick,
  className,
  children,
  ...props
}: GuardedButtonProps) {
  if (!blockedReason) {
    return (
      <Button onClick={onClick} className={className} {...props}>
        {children}
      </Button>
    )
  }
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          {...props}
          aria-disabled="true"
          aria-describedby={undefined}
          onClick={(e) => e.preventDefault()}
          className={cn('cursor-not-allowed opacity-50 hover:bg-inherit', className)}
        >
          {children}
          <span className="sr-only"> (unavailable: {blockedReason})</span>
        </Button>
      </TooltipTrigger>
      <TooltipContent>{blockedReason}</TooltipContent>
    </Tooltip>
  )
}
