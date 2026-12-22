import { ArrowRight, GitCompareArrows, Minus, Plus } from 'lucide-react'
import { usePolicyVersion, type PolicyVersionDetail, type PolicyVersionSummary } from '@/api'
import { ErrorState } from '@/components/ErrorState'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card'
import { TONE_CLASSES } from '@/lib/status'
import { cn } from '@/lib/utils'
import { diffRequirements, type NodeChange } from './rules'

interface Props {
  current: PolicyVersionDetail
  /** Other versions of the same policy number. */
  siblings: PolicyVersionSummary[]
  baseId: string
  onBaseChange: (id: string) => void
}

/** "Compare with vN": parameter-level differences between two versions of the same policy. */
export function ComparePanel({ current, siblings, baseId, onBaseChange }: Props) {
  const base = usePolicyVersion(baseId)
  const baseVersion = siblings.find((s) => s.id === baseId)?.version

  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <CardTitle className="flex items-center gap-2">
            <GitCompareArrows className="text-muted-foreground size-4" aria-hidden="true" />
            Compare versions
          </CardTitle>
          <CardDescription>
            Differences between v{current.version} and v{baseVersion ?? '…'}.
          </CardDescription>
        </div>
        <Select value={baseId} onValueChange={onBaseChange}>
          <SelectTrigger className="w-44" aria-label="Compare against version">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {siblings.map((s) => (
              <SelectItem key={s.id} value={s.id}>
                Compare with v{s.version}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </CardHeader>
      <CardContent>
        {base.isLoading ? (
          <div role="status" aria-label="Loading comparison" className="space-y-2">
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-12 w-full" />
          </div>
        ) : base.error ? (
          <ErrorState error={base.error} onRetry={() => void base.refetch()} />
        ) : base.data ? (
          <ChangeList
            changes={diffRequirements(base.data.requirements, current.requirements)}
            hashesDiffer={base.data.config_hash !== current.config_hash}
          />
        ) : null}
      </CardContent>
    </Card>
  )
}

function ChangeList({ changes, hashesDiffer }: { changes: NodeChange[]; hashesDiffer: boolean }) {
  if (!changes.length) {
    return (
      <p className="text-muted-foreground text-[13px]">
        {hashesDiffer
          ? 'No differences in requirement parameters, wording or questions (the configuration hash differs in other fields).'
          : 'These versions have identical requirements.'}
      </p>
    )
  }
  return (
    <ul className="divide-y rounded-lg border" aria-label="Requirement changes">
      {changes.map((c) => (
        <li key={c.key} className="space-y-1.5 px-4 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="bg-muted rounded border px-1.5 py-0.5 font-mono text-[11px] font-medium">
              {c.key}
            </span>
            <span className="text-sm font-medium">{c.title}</span>
            <span
              className={cn(
                'inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[11px] font-medium',
                c.kind === 'added'
                  ? TONE_CLASSES.green
                  : c.kind === 'removed'
                    ? TONE_CLASSES.red
                    : TONE_CLASSES.amber,
              )}
            >
              {c.kind === 'added' ? (
                <Plus className="size-3" aria-hidden="true" />
              ) : c.kind === 'removed' ? (
                <Minus className="size-3" aria-hidden="true" />
              ) : null}
              {c.kind === 'added' ? 'Added' : c.kind === 'removed' ? 'Removed' : 'Changed'}
            </span>
          </div>
          {c.changes.map((ch) =>
            ch.label === 'Title' || ch.label === 'Documentation question' ? (
              <div key={ch.label} className="space-y-1 text-[13px]">
                <p className="text-muted-foreground">{ch.label}</p>
                <p className="text-muted-foreground line-through decoration-1">{ch.from}</p>
                <p className="font-medium">{ch.to}</p>
              </div>
            ) : (
              <p key={ch.label} className="flex flex-wrap items-center gap-2 text-[13px]">
                <span className="text-muted-foreground">{ch.label}</span>
                <span className="bg-muted rounded px-1.5 py-0.5 font-mono text-xs line-through decoration-1">
                  {ch.from}
                </span>
                <ArrowRight className="text-muted-foreground size-3.5" aria-label="changed to" />
                <span className="bg-accent text-accent-foreground rounded px-1.5 py-0.5 font-mono text-xs font-semibold">
                  {ch.to}
                </span>
              </p>
            ),
          )}
        </li>
      ))}
    </ul>
  )
}
