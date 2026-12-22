import { FlaskConical, Landmark } from 'lucide-react'
import { TONE_CLASSES } from '@/lib/status'
import { cn } from '@/lib/utils'

/** Policy mode chip: fictional demo (never a real payer's rules) vs real mapping. Icon + text. */
export function ModeBadge({ mode, className }: { mode: string; className?: string }) {
  const demo = mode === 'fictional_demo'
  const Icon = demo ? FlaskConical : Landmark
  return (
    <span
      title={
        demo
          ? 'Written for this demo; does not represent any real payer or clinical guidance.'
          : 'Mapped from a real payer policy document.'
      }
      className={cn(
        'inline-flex w-fit items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium whitespace-nowrap',
        demo ? TONE_CLASSES.blue : TONE_CLASSES.violet,
        className,
      )}
    >
      <Icon className="size-3.5" aria-hidden="true" />
      {demo ? 'Fictional demo' : 'Real mapping'}
    </span>
  )
}
