import {
  Activity,
  AlertOctagon,
  Briefcase,
  CheckCircle2,
  FilePlus2,
  FlaskConical,
  Hourglass,
  ScrollText,
  Sparkles,
} from 'lucide-react'
import { Link } from 'react-router'
import { useCases, useHealth } from '@/api'
import {
  EmptyState,
  ErrorState,
  PageHeader,
  StatCard,
  StatCardSkeleton,
  StatGrid,
  StatusBadge,
  TableSkeleton,
  Timestamp,
} from '@/components'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { lateralityLabel, procedureLabel } from '@/lib/labels'

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3 py-2 text-[13px]">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="font-medium">{children}</dd>
    </div>
  )
}

/** System status card: execution mode, LLM configuration, API and database health. */
function SystemStatus() {
  const { data, isLoading, error, refetch } = useHealth()
  return (
    <Card>
      <CardHeader>
        <CardTitle>System status</CardTitle>
        <CardDescription>Live from the API health endpoint.</CardDescription>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <TableSkeleton rows={4} cols={2} />
        ) : error || !data ? (
          <ErrorState
            error={error}
            title="Health check failed"
            onRetry={() => void refetch()}
            className="py-6"
          />
        ) : (
          <dl className="divide-y">
            <Row label="Execution mode">
              {data.execution_mode === 'llm' ? (
                <span className="inline-flex items-center gap-1.5">
                  <Sparkles className="text-tone-violet-fg size-3.5" aria-hidden="true" /> LLM
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5">
                  <FlaskConical className="text-tone-blue-fg size-3.5" aria-hidden="true" /> Demo
                  (offline)
                </span>
              )}
            </Row>
            {data.execution_mode === 'llm' && (
              <Row label="LLM credentials">
                {data.llm_configured ? 'Configured' : 'Not configured'}
              </Row>
            )}
            <Row label="API">
              <span className="inline-flex items-center gap-1.5">
                <span className="size-2 rounded-full bg-emerald-500" aria-hidden="true" /> Online ·
                v{data.version}
              </span>
            </Row>
            <Row label="Database">
              <span className="inline-flex items-center gap-1.5">
                <span
                  className={`size-2 rounded-full ${data.database === 'ok' ? 'bg-emerald-500' : 'bg-red-500'}`}
                  aria-hidden="true"
                />
                {data.database === 'ok' ? 'Connected' : 'Unavailable'}
              </span>
            </Row>
          </dl>
        )}
      </CardContent>
    </Card>
  )
}

export function DashboardPage() {
  const cases = useCases({ limit: 100 })
  const items = cases.data?.items ?? []
  const count = (status: string) => items.filter((c) => c.latest_run?.status === status).length
  const total = cases.data?.total ?? 0
  const partial = !!cases.data && total > items.length
  const recent = items.slice(0, 6)

  return (
    <>
      <PageHeader
        title="Dashboard"
        description="Documentation checks against confirmed policies, with every finding cited and a person in the loop."
        actions={
          <Button asChild>
            <Link to="/cases/new">
              <FilePlus2 /> New case
            </Link>
          </Button>
        }
      />

      {cases.isLoading ? (
        <StatGrid>
          {Array.from({ length: 4 }).map((_, i) => (
            <StatCardSkeleton key={i} />
          ))}
        </StatGrid>
      ) : cases.error ? (
        <Card>
          <ErrorState
            error={cases.error}
            title="Could not load case statistics"
            onRetry={() => void cases.refetch()}
          />
        </Card>
      ) : (
        <StatGrid>
          <StatCard
            label="Cases"
            value={total}
            icon={Briefcase}
            tone="blue"
            hint="All synthetic cases"
            to="/cases"
          />
          <StatCard
            label="Awaiting review"
            value={count('awaiting_review')}
            icon={Hourglass}
            tone="violet"
            hint="Need a reviewer"
            to="/cases?run=awaiting_review"
          />
          <StatCard
            label="Completed"
            value={count('completed')}
            icon={CheckCircle2}
            tone="green"
            hint="Report is final"
            to="/cases?run=completed"
          />
          <StatCard
            label="Failed"
            value={count('failed')}
            icon={AlertOctagon}
            tone="red"
            hint="Need attention"
            to="/cases?run=failed"
          />
        </StatGrid>
      )}

      <p className="text-muted-foreground mt-2 text-xs">
        Run counts use each case&apos;s latest run
        {partial ? ` across the newest ${items.length} of ${total} cases` : ''}.
      </p>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="flex-row items-center justify-between">
            <div className="space-y-1">
              <CardTitle>Recent cases</CardTitle>
              <CardDescription>The six most recently created cases.</CardDescription>
            </div>
            <Button asChild variant="ghost" size="sm">
              <Link to="/cases">View all</Link>
            </Button>
          </CardHeader>
          <CardContent className="px-0 pb-0">
            {cases.isLoading ? (
              <TableSkeleton rows={5} cols={4} />
            ) : cases.error ? null : recent.length === 0 ? (
              <EmptyState
                title="No cases yet"
                description="Create your first synthetic case to start a documentation check."
                action={
                  <Button asChild size="sm">
                    <Link to="/cases/new">New case</Link>
                  </Button>
                }
              />
            ) : (
              <ul className="divide-y border-t">
                {recent.map((c) => (
                  <li key={c.id}>
                    <Link
                      to={`/cases/${c.id}`}
                      className="hover:bg-muted/40 flex items-center gap-4 px-5 py-3 transition-colors"
                    >
                      <div className="min-w-0 flex-1">
                        <p className="font-mono text-xs font-medium">{c.synthetic_patient_ref}</p>
                        <p className="text-muted-foreground truncate text-xs">
                          {procedureLabel(c.procedure)} · {lateralityLabel(c.laterality)} ·{' '}
                          <span className="tabular">{c.document_counts.total} docs</span>
                        </p>
                      </div>
                      {c.latest_run ? (
                        <StatusBadge kind="run" value={c.latest_run.status} />
                      ) : (
                        <span className="text-muted-foreground text-xs">No run</span>
                      )}
                      <span className="hidden w-24 text-right text-xs sm:block">
                        <Timestamp value={c.created_at} />
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <div className="space-y-4">
          <SystemStatus />
          <Card>
            <CardHeader>
              <CardTitle>Quick actions</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-2">
              <Button asChild variant="outline" className="justify-start">
                <Link to="/cases/new">
                  <FilePlus2 /> Create a case
                </Link>
              </Button>
              <Button asChild variant="outline" className="justify-start">
                <Link to="/cases?run=awaiting_review">
                  <Hourglass /> Review pending runs
                </Link>
              </Button>
              <Button asChild variant="outline" className="justify-start">
                <Link to="/policies">
                  <ScrollText /> Inspect policies
                </Link>
              </Button>
              <Button asChild variant="outline" className="justify-start">
                <Link to="/runs">
                  <Activity /> Run activity
                </Link>
              </Button>
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  )
}
