import { useMemo } from 'react'
import type { ColumnDef } from '@tanstack/react-table'
import { Activity, FlaskConical, Sparkles, X } from 'lucide-react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { useRuns, type RunListItem } from '@/api'
import {
  DataTable,
  EmptyState,
  FilterSelect,
  PageHeader,
  StatusBadge,
  Timestamp,
  type FilterOption,
} from '@/components'
import { durationMs, formatDuration } from '@/components/runs/runUtils'
import { Button } from '@/components/ui/button'
import { statusMeta, STATUS_META } from '@/lib/status'

const STATUS_OPTIONS: FilterOption[] = Object.keys(STATUS_META.run).map((v) => ({
  value: v,
  label: statusMeta('run', v).label,
}))
const REVIEW_OPTIONS: FilterOption[] = Object.keys(STATUS_META.review).map((v) => ({
  value: v,
  label: statusMeta('review', v).label,
}))

/** `/runs`: every analysis run across cases. Filters are server-side and live in the URL. */
export function RunsPage() {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const status = params.get('status') ?? ''
  const review = params.get('review') ?? ''
  const caseId = params.get('case') ?? ''

  const runs = useRuns({ status, review_status: review, case_id: caseId, limit: 100 })

  const setFilter = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }

  const columns = useMemo<ColumnDef<RunListItem>[]>(
    () => [
      {
        id: 'ref',
        accessorFn: (r) => r.synthetic_patient_ref,
        header: 'Case ref',
        meta: { label: 'Case ref' },
        cell: ({ row }) => (
          <Link
            to={`/cases/${row.original.case_id}`}
            onClick={(e) => e.stopPropagation()}
            className="text-primary font-mono text-xs font-medium hover:underline"
          >
            {row.original.synthetic_patient_ref}
          </Link>
        ),
      },
      {
        id: 'status',
        accessorFn: (r) => r.status,
        header: 'Status',
        meta: { label: 'Status' },
        cell: ({ row }) => <StatusBadge kind="run" value={row.original.status} />,
      },
      {
        id: 'review',
        accessorFn: (r) => r.review_status,
        header: 'Review',
        meta: { label: 'Review status', className: 'hidden md:table-cell' },
        cell: ({ row }) => <StatusBadge kind="review" value={row.original.review_status} />,
      },
      {
        id: 'stage',
        accessorFn: (r) => r.stage ?? '',
        header: 'Stage',
        meta: { label: 'Stage', className: 'hidden xl:table-cell' },
        cell: ({ row }) =>
          row.original.stage ? (
            <span className="font-mono text-xs">{row.original.stage}</span>
          ) : (
            <span className="text-muted-foreground">—</span>
          ),
      },
      {
        id: 'mode',
        accessorFn: (r) => `${r.execution_mode} ${r.model_id ?? ''}`,
        header: 'Mode / model',
        meta: { label: 'Mode / model', className: 'hidden lg:table-cell' },
        cell: ({ row }) => {
          const llm = row.original.execution_mode === 'llm'
          const Icon = llm ? Sparkles : FlaskConical
          return (
            <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
              <Icon
                className={llm ? 'text-tone-violet-fg size-3.5' : 'text-tone-blue-fg size-3.5'}
                aria-hidden="true"
              />
              <span>{llm ? 'LLM' : 'Demo'}</span>
              {row.original.model_id && (
                <span className="text-muted-foreground font-mono text-xs">
                  {row.original.model_id}
                </span>
              )}
            </span>
          )
        },
      },
      {
        id: 'error',
        accessorFn: (r) => r.error_code ?? '',
        header: 'Error',
        meta: { label: 'Error code', className: 'hidden xl:table-cell' },
        cell: ({ row }) =>
          row.original.error_code ? (
            <span className="text-tone-red-fg font-mono text-xs">{row.original.error_code}</span>
          ) : (
            <span className="text-muted-foreground">—</span>
          ),
      },
      {
        id: 'duration',
        accessorFn: (r) => durationMs(r.started_at, r.completed_at) ?? -1,
        header: 'Duration',
        meta: { label: 'Duration', className: 'text-right' },
        cell: ({ row }) => (
          <span className="tabular text-muted-foreground">
            {formatDuration(durationMs(row.original.started_at, row.original.completed_at))}
          </span>
        ),
      },
      {
        id: 'created',
        accessorFn: (r) => r.created_at,
        header: 'Created',
        meta: { label: 'Created', className: 'text-right' },
        cell: ({ row }) => <Timestamp value={row.original.created_at} />,
      },
    ],
    [],
  )

  const total = runs.data?.total ?? 0
  const shown = runs.data?.items.length ?? 0
  const filtered = !!(status || review || caseId)

  return (
    <>
      <PageHeader
        title="Runs"
        description="Every analysis run across cases, newest first. Select a run to open it in its case workspace."
      />
      <DataTable<RunListItem>
        caption="Runs"
        columns={columns}
        data={runs.data?.items ?? []}
        isLoading={runs.isLoading}
        error={runs.error}
        onRetry={() => void runs.refetch()}
        searchPlaceholder="Search runs…"
        getRowId={(r) => r.id}
        onRowClick={(r) => void navigate(`/cases/${r.case_id}?run=${r.id}`)}
        initialSorting={[{ id: 'created', desc: true }]}
        toolbar={
          <>
            <FilterSelect
              label="Status"
              value={status}
              onChange={(v) => setFilter('status', v)}
              options={STATUS_OPTIONS}
            />
            <FilterSelect
              label="Review status"
              value={review}
              onChange={(v) => setFilter('review', v)}
              options={REVIEW_OPTIONS}
            />
            {caseId && (
              <Button variant="outline" size="sm" onClick={() => setFilter('case', '')}>
                Single case <X />
              </Button>
            )}
          </>
        }
        empty={
          !filtered && total === 0 ? (
            <EmptyState
              icon={Activity}
              title="No runs yet"
              description="Runs appear here once you start an analysis from a case workspace."
              action={
                <Button asChild>
                  <Link to="/cases">Go to cases</Link>
                </Button>
              }
            />
          ) : undefined
        }
      />
      {runs.data && (
        <p className="text-muted-foreground mt-2 text-xs" aria-live="polite">
          {total > shown
            ? `Showing the newest ${shown} of ${total} runs${filtered ? ' matching the filters' : ''}.`
            : `${total} ${total === 1 ? 'run' : 'runs'}${filtered ? ' matching the filters' : ''}.`}
        </p>
      )}
    </>
  )
}
