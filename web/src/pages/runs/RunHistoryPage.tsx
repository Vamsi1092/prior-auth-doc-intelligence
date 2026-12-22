import { ArrowLeft, History, Play } from 'lucide-react'
import { Link, useParams } from 'react-router'
import { useCase, useCaseRunDetails } from '@/api'
import { EmptyState, ErrorState, PageHeader } from '@/components'
import { RunCard } from '@/components/runs'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { TONE_CLASSES, statusMeta } from '@/lib/status'

/** Timeline node colour follows the run status tone. */
function nodeTone(status: string) {
  return TONE_CLASSES[statusMeta('run', status).tone]
}

/** `/cases/:caseId/runs`: every immutable run of the case, newest first (FR-23). */
export function RunHistoryPage() {
  const { caseId } = useParams()
  const caseQ = useCase(caseId)
  const { list, details } = useCaseRunDetails(caseId)
  const runs = list.data ?? []
  const ref = caseQ.data?.synthetic_patient_ref

  return (
    <>
      <PageHeader
        eyebrow={
          <Link
            to={`/cases/${caseId}`}
            className="text-muted-foreground hover:text-foreground inline-flex items-center gap-1 text-xs"
          >
            <ArrowLeft className="size-3.5" aria-hidden="true" /> Back to workspace
          </Link>
        }
        title={
          <span className="inline-flex flex-wrap items-baseline gap-x-2">
            Run history
            {ref && (
              <span className="text-muted-foreground font-mono text-base font-medium">{ref}</span>
            )}
          </span>
        }
        description="Every analysis run is immutable: its inputs, configuration and findings never change. New evidence means a new run."
        actions={
          <Button asChild variant="outline">
            <Link to={`/cases/${caseId}`}>
              <Play /> Open workspace
            </Link>
          </Button>
        }
      />

      {list.isLoading ? (
        <div role="status" aria-label="Loading runs" className="space-y-4">
          <Skeleton className="h-16" />
          <Skeleton className="h-16" />
        </div>
      ) : list.error ? (
        <Card>
          <ErrorState
            error={list.error}
            title="Could not load runs"
            onRetry={() => void list.refetch()}
          />
        </Card>
      ) : runs.length === 0 ? (
        <Card>
          <EmptyState
            icon={History}
            title="No runs yet"
            description="Start an analysis from the case workspace. Each run appears here with its exact inputs."
            action={
              <Button asChild>
                <Link to={`/cases/${caseId}`}>
                  <Play /> Go to workspace
                </Link>
              </Button>
            }
          />
        </Card>
      ) : (
        <>
          <p className="text-muted-foreground mb-4 text-[13px]" aria-live="polite">
            {runs.length} {runs.length === 1 ? 'run' : 'runs'}, newest first.
          </p>
          <ol className="relative space-y-4" aria-label="Runs">
            {runs.map((run, i) => {
              const q = details[i]
              const prevRun = runs[i + 1]
              return (
                <li key={run.id} className="relative pl-9">
                  {i < runs.length - 1 && (
                    <span
                      className="bg-border absolute top-8 -bottom-4 left-[13px] w-px"
                      aria-hidden="true"
                    />
                  )}
                  <span
                    className={cn(
                      'absolute top-3.5 left-0 flex size-7 items-center justify-center rounded-full border text-[11px] font-semibold',
                      nodeTone(run.status),
                    )}
                    aria-hidden="true"
                  >
                    {runs.length - i}
                  </span>
                  <RunCard
                    run={run}
                    number={runs.length - i}
                    detail={q?.data}
                    detailLoading={!!q?.isLoading}
                    detailError={q?.error}
                    onRetry={() => void q?.refetch()}
                    previous={prevRun ? details[i + 1]?.data : undefined}
                    hasPrevious={!!prevRun}
                    defaultOpen={i === 0 || runs.length <= 2}
                  />
                </li>
              )
            })}
          </ol>
        </>
      )}
    </>
  )
}
