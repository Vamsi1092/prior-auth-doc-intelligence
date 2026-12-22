import type { LucideIcon } from 'lucide-react'
import { Link } from 'react-router'
import { Card, CardContent } from '@/components/ui/card'
import { cn } from '@/lib/utils'
import { TONE_CLASSES, type Tone } from '@/lib/status'

interface StatCardProps {
  label: string
  value: React.ReactNode
  icon?: LucideIcon
  tone?: Tone
  /** Secondary line: context such as "of 12 cases". */
  hint?: React.ReactNode
  /** Makes the whole card a link (e.g. to a filtered list). */
  to?: string
}

/** One KPI. Place several in <StatGrid>. */
export function StatCard({ label, value, icon: Icon, tone = 'slate', hint, to }: StatCardProps) {
  const body = (
    <Card
      className={cn('h-full transition-colors', to && 'hover:border-primary/40 hover:bg-accent/30')}
    >
      <CardContent className="flex items-start justify-between gap-3 pt-4">
        <div className="min-w-0 space-y-1.5">
          <p className="text-muted-foreground text-[13px] font-medium">{label}</p>
          <p className="tabular text-3xl leading-none font-semibold tracking-tight">{value}</p>
          {hint && <p className="text-muted-foreground text-xs">{hint}</p>}
        </div>
        {Icon && (
          <div
            className={cn(
              'flex size-9 shrink-0 items-center justify-center rounded-lg border',
              TONE_CLASSES[tone],
            )}
          >
            <Icon className="size-4.5" aria-hidden="true" />
          </div>
        )}
      </CardContent>
    </Card>
  )
  return to ? (
    <Link to={to} className="block rounded-xl">
      {body}
    </Link>
  ) : (
    body
  )
}

/** Responsive KPI row: 1 / 2 / 4 columns. */
export function StatGrid({
  children,
  className,
}: {
  children: React.ReactNode
  className?: string
}) {
  return <div className={cn('grid gap-4 sm:grid-cols-2 xl:grid-cols-4', className)}>{children}</div>
}
