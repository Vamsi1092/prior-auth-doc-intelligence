import * as React from 'react'
import { X } from 'lucide-react'
import { Dialog as D } from 'radix-ui'
import { cn } from '@/lib/utils'

/** Right-hand side sheet built on Radix Dialog (focus trap, Esc, focus return). */
const Sheet = D.Root

function SheetContent({ className, children, ...props }: React.ComponentProps<typeof D.Content>) {
  return (
    <D.Portal>
      <D.Overlay className="animate-in fade-in-0 fixed inset-0 z-50 bg-black/40" />
      <D.Content
        className={cn(
          'bg-card animate-in slide-in-from-right fixed inset-y-0 right-0 z-50 flex w-full flex-col border-l shadow-2xl duration-200 sm:max-w-2xl',
          className,
        )}
        {...props}
      >
        {children}
        <D.Close
          className="text-muted-foreground hover:text-foreground hover:bg-accent absolute top-3 right-3 inline-flex size-8 items-center justify-center rounded-md"
          aria-label="Close"
        >
          <X className="size-4" />
        </D.Close>
      </D.Content>
    </D.Portal>
  )
}
function SheetTitle({ className, ...props }: React.ComponentProps<typeof D.Title>) {
  return <D.Title className={cn('text-sm font-semibold', className)} {...props} />
}
function SheetDescription({ className, ...props }: React.ComponentProps<typeof D.Description>) {
  return <D.Description className={cn('text-muted-foreground text-xs', className)} {...props} />
}

export { Sheet, SheetContent, SheetTitle, SheetDescription }
