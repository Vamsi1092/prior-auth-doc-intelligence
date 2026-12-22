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
import { useCases, useHealth, useRuns, useStats, type Stats } from '@/api'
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
import { statusMeta, type Tone } from '@/lib/status'
import { cn } from '@/lib/utils'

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
            {data.execution_mode === 'llm' && data.llm_model && (
              <Row label="Model">
                <span className="font-mono text-xs">{data.llm_model}</span>
              </Row>
            )}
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

const BAR_CLASS: Record<Tone, string> = {
  green: 'bg-tone-green-fg',
  amber: 'bg-tone-amber-fg',
  red: 'bg-tone-red-fg',
  orange: 'bg-tone-orange-fg',
  violet: 'bg-tone-violet-fg',
  blue: 'bg-tone-blue-fg',
  slate: 'bg-tone-slate-fg',
}
const STATUS_ORDER = [
  'awaiting_review',
  'completed',
  'running',
  'queued',
  'finalizing',
  'failed',
  'cancelled',
] as const

/** Runs by status: one proportional bar plus an exact, linked legend (never colour alone). */
function RunsByStatus({ stats }: { stats: Stats }) {
  const total = stats.runs_total
  const rows = STATUS_ORDER.map((s) => ({
    status: s,
    n: stats.runs_by_status[s] ?? 0,
    meta: statusMeta('run', s),
  }))
  return (
    <Card>
      <CardHeader>
        <CardTitle>Runs by status</CardTitle>
        <CardDescription>
          <span className="tabular">{total}</span> {total === 1 ? 'run' : 'runs'} across all cases.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {total === 0 ? (
          <p className="text-muted-foreground py-2 text-[13px]">No runs yet.</p>
        ) : (
          <>
            <div
              className="bg-muted mb-3 flex h-2 overflow-hidden rounded-full"
              role="img"
              aria-label={rows
                .filter((r) => r.n)
                .map((r) => `${r.meta.label} ${r.n}`)
                .join(', ')}
            >
              {rows
                .filter((r) => r.n)
                .map((r) => (
                  <div
                    key={r.status}
                    className={cn('h-full', BAR_CLASS[r.meta.tone])}
                    style={{ width: `${(r.n / total) * 100}%` }}
                  />
                ))}
            </div>
            <ul className="divide-y">
              {rows.map((r) => (
                <li key={r.status}>
                  <Link
                    to={`/runs?status=${r.status}`}
                    className="hover:bg-muted/40 -mx-2 flex items-center gap-2 rounded px-2 py-1.5 text-[13px]"
                  >
                    <span
                      className={cn('size-2 rounded-full', BAR_CLASS[r.meta.tone])}
                      aria-hidden="true"
                    />
                    <span className="flex-1">{r.meta.label}</span>
                    <span className="tabular font-medium">{r.n}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </>
        )}
      </CardContent>
    </Card>
  )
}

/** Runs waiting for a reviewer, with the case ref and how long they have waited. */
function NeedsReview() {
  const q = useRuns({ status: 'awaiting_review', limit: 6 })
  const items = q.data?.items ?? []
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between">
        <div className="space-y-1">
          <CardTitle>Needs review</CardTitle>
          <CardDescription>Runs awaiting a reviewer, newest first.</CardDescription>
        </div>
        <Button asChild variant="ghost" size="sm">
          <Link to="/runs?status=awaiting_review">View all</Link>
        </Button>
      </CardHeader>
      <CardContent className="px-0 pb-0">
        {q.isLoading ? (
          <TableSkeleton rows={3} cols={3} />
        ) : q.error ? (
          <ErrorState
            error={q.error}
            title="Could not load runs awaiting review"
            onRetry={() => void q.refetch()}
            className="py-6"
          />
        ) : items.length === 0 ? (
          <EmptyState
            icon={CheckCircle2}
            title="Nothing waiting"
            description="No run is waiting for a reviewer."
            className="py-8"
          />
        ) : (
          <ul className="divide-y border-t">
            {items.map((r) => (
              <li key={r.id}>
                <Link
                  to={`/cases/${r.case_id}?run=${r.id}`}
                  className="hover:bg-muted/40 flex items-center gap-4 px-5 py-2.5 transition-colors"
                >
                  <span className="text-primary font-mono text-xs font-medium">
                    {r.synthetic_patient_ref}
                  </span>
                  <StatusBadge kind="review" value={r.review_status} compact />
                  <span className="ml-auto text-xs">
                    <span className="text-muted-foreground">Waiting </span>
                    <Timestamp value={r.completed_at ?? r.created_at} />
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}

export function DashboardPage() {
  const cases = useCases({ limit: 6 })
  const stats = useStats()
  const s = stats.data
  const recent = cases.data?.items ?? []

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

      {stats.isLoading ? (
        <StatGrid>
          {Array.from({ length: 4 }).map((_, i) => (
            <StatCardSkeleton key={i} />
          ))}
        </StatGrid>
      ) : stats.error || !s ? (
        <Card>
          <ErrorState
            error={stats.error}
            title="Could not load statistics"
            onRetry={() => void stats.refetch()}
          />
        </Card>
      ) : (
        <StatGrid>
          <StatCard
            label="Cases"
            value={s.cases_total}
            icon={Briefcase}
            tone="blue"
            hint={`${s.cases_without_runs} without a run`}
            to="/cases"
          />
          <StatCard
            label="Awaiting review"
            value={s.open_review_count}
            icon={Hourglass}
            tone="violet"
            hint="Runs need a reviewer"
            to="/runs?status=awaiting_review"
          />
          <StatCard
            label="Completed"
            value={s.runs_by_status.completed}
            icon={CheckCircle2}
            tone="green"
            hint="Report is final"
            to="/runs?status=completed"
          />
          <StatCard
            label="Failed"
            value={s.runs_by_status.failed}
            icon={AlertOctagon}
            tone="red"
            hint="Need attention"
            to="/runs?status=failed"
          />
        </StatGrid>
      )}

      {s && (
        <p className="text-muted-foreground mt-2 text-xs">
          Exact counts across all {s.runs_total} runs and {s.cases_total} cases.
        </p>
      )}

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
            ) : cases.error ? (
              <ErrorState
                error={cases.error}
                title="Could not load cases"
                onRetry={() => void cases.refetch()}
                className="py-6"
              />
            ) : recent.length === 0 ? (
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
                <Link to="/runs?status=awaiting_review">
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

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <NeedsReview />
        </div>
        {s && <RunsByStatus stats={s} />}
      </div>
    </>
  )
}
