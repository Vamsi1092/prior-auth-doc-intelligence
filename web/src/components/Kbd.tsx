import { cn } from '@/lib/utils'

/** Keyboard hint: <Kbd>/</Kbd> or <Kbd>Ctrl</Kbd> + <Kbd>K</Kbd>. */
export function Kbd({ className, ...props }: React.ComponentProps<'kbd'>) {
  return (
    <kbd
      className={cn(
        'bg-muted text-muted-foreground pointer-events-none inline-flex h-5 min-w-5 items-center justify-center rounded border px-1 font-mono text-[11px] font-medium select-none',
        className,
      )}
      {...props}
    />
  )
}
