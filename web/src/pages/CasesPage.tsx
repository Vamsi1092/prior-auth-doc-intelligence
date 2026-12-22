import { useMemo } from 'react'
import type { ColumnDef } from '@tanstack/react-table'
import { FilePlus2, FolderOpen } from 'lucide-react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { useCases, usePolicyVersions, type CaseListItem } from '@/api'
import {
  DataTable,
  EmptyState,
  FilterSelect,
  PageHeader,
  StatusBadge,
  Timestamp,
  type FilterOption,
} from '@/components'
import { Button } from '@/components/ui/button'
import { lateralityLabel, pathwayLabel, pathwayShort, procedureLabel } from '@/lib/labels'
import { statusMeta, STATUS_META } from '@/lib/status'
import { cn } from '@/lib/utils'

const NO_RUN = 'none'
const RUN_OPTIONS: FilterOption[] = [
  { value: NO_RUN, label: 'No run yet' },
  ...Object.keys(STATUS_META.run).map((v) => ({ value: v, label: statusMeta('run', v).label })),
]
const REVIEW_OPTIONS: FilterOption[] = Object.keys(STATUS_META.review).map((v) => ({
  value: v,
  label: statusMeta('review', v).label,
}))

/**
 * Cases list: the REFERENCE implementation for data pages (query hook -> DataTable with
 * search, URL-synced filters, loading / empty / error states, row click -> workspace).
 * Filters live in the URL (?run=awaiting_review&review=unreviewed) so they are linkable.
 */
export function CasesPage() {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const runFilter = params.get('run') ?? ''
  const reviewFilter = params.get('review') ?? ''

  const cases = useCases({ limit: 100 })
  const policies = usePolicyVersions()

  const policyLabel = useMemo(() => {
    const map = new Map<string, string>()
    for (const p of policies.data ?? []) map.set(p.id, `${p.policy_number} v${p.version}`)
    return map
  }, [policies.data])

  const setFilter = (key: 'run' | 'review', value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }

  const rows = useMemo(() => {
    return (cases.data?.items ?? []).filter((c) => {
      const run = c.latest_run?.status ?? NO_RUN
      if (runFilter && run !== runFilter) return false
      if (reviewFilter && c.latest_run?.review_status !== reviewFilter) return false
      return true
    })
  }, [cases.data, runFilter, reviewFilter])

  const columns = useMemo<ColumnDef<CaseListItem>[]>(
    () => [
      {
        id: 'ref',
        accessorFn: (c) => c.synthetic_patient_ref,
        header: 'Case ref',
        meta: { label: 'Case ref' },
        cell: ({ row }) => (
          <Link
            to={`/cases/${row.original.id}`}
            onClick={(e) => e.stopPropagation()}
            className="text-primary font-mono text-xs font-medium hover:underline"
          >
            {row.original.synthetic_patient_ref}
          </Link>
        ),
      },
      {
        id: 'procedure',
        accessorFn: (c) => `${procedureLabel(c.procedure)} ${lateralityLabel(c.laterality)}`,
        header: 'Procedure',
        meta: { label: 'Procedure' },
        cell: ({ row }) => (
          <span className="whitespace-nowrap">
            {procedureLabel(row.original.procedure)}
            <span className="text-muted-foreground">
              {' '}
              · {lateralityLabel(row.original.laterality)}
            </span>
          </span>
        ),
      },
      {
        id: 'pathway',
        accessorFn: (c) => pathwayLabel(c.selected_pathway),
        header: 'Pathway',
        meta: { label: 'Pathway', className: 'hidden lg:table-cell' },
        cell: ({ row }) => (
          <span title={pathwayLabel(row.original.selected_pathway)}>
            {pathwayShort(row.original.selected_pathway)}
          </span>
        ),
      },
      {
        id: 'scope',
        accessorFn: (c) => c.scope_status,
        header: 'Scope',
        meta: { label: 'Scope' },
        cell: ({ row }) => <StatusBadge kind="scope" value={row.original.scope_status} />,
      },
      {
        id: 'policy',
        accessorFn: (c) => policyLabel.get(c.policy_version_id) ?? '',
        header: 'Policy',
        meta: { label: 'Policy version', className: 'hidden xl:table-cell' },
        cell: ({ getValue }) => (
          <span className="font-mono text-xs">{(getValue() as string) || '—'}</span>
        ),
      },
      {
        id: 'documents',
        accessorFn: (c) => c.document_counts.total,
        header: 'Documents',
        meta: { label: 'Documents', className: 'text-right' },
        cell: ({ row }) => {
          const d = row.original.document_counts
          if (d.total === 0) return <span className="text-muted-foreground">None</span>
          return (
            <span className="tabular whitespace-nowrap">
              <span title="Processed">{d.processed}</span>
              <span className="text-muted-foreground"> / {d.total}</span>
              {d.failed > 0 && (
                <span className="text-tone-red-fg ml-1.5 text-xs font-medium">
                  {d.failed} failed
                </span>
              )}
            </span>
          )
        },
      },
      {
        id: 'run',
        accessorFn: (c) => c.latest_run?.status ?? 'zzz',
        header: 'Latest run',
        meta: { label: 'Latest run' },
        cell: ({ row }) =>
          row.original.latest_run ? (
            <StatusBadge kind="run" value={row.original.latest_run.status} />
          ) : (
            <span className="text-muted-foreground text-xs">No run</span>
          ),
      },
      {
        id: 'review',
        accessorFn: (c) => c.latest_run?.review_status ?? 'zzz',
        header: 'Review',
        meta: { label: 'Review status', className: 'hidden md:table-cell' },
        cell: ({ row }) =>
          row.original.latest_run ? (
            <StatusBadge kind="review" value={row.original.latest_run.review_status} />
          ) : (
            <span className="text-muted-foreground">—</span>
          ),
      },
      {
        id: 'created',
        accessorFn: (c) => c.created_at,
        header: 'Created',
        meta: { label: 'Created', className: 'text-right' },
        cell: ({ row }) => <Timestamp value={row.original.created_at} />,
      },
    ],
    [policyLabel],
  )

  const total = cases.data?.total ?? 0
  const capped = cases.data && total > cases.data.items.length

  return (
    <>
      <PageHeader
        title="Cases"
        description="Synthetic prior-authorization packets. Open a case to analyse its documents and review the evidence."
        actions={
          <Button asChild>
            <Link to="/cases/new">
              <FilePlus2 /> New case
            </Link>
          </Button>
        }
      />
      <DataTable<CaseListItem>
        caption="Cases"
        columns={columns}
        data={rows}
        isLoading={cases.isLoading}
        error={cases.error}
        onRetry={() => void cases.refetch()}
        searchPlaceholder="Search cases…"
        getRowId={(c) => c.id}
        onRowClick={(c) => void navigate(`/cases/${c.id}`)}
        initialSorting={[{ id: 'created', desc: true }]}
        toolbar={
          <>
            <FilterSelect
              label="Run status"
              value={runFilter}
              onChange={(v) => setFilter('run', v)}
              options={RUN_OPTIONS}
            />
            <FilterSelect
              label="Review status"
              value={reviewFilter}
              onChange={(v) => setFilter('review', v)}
              options={REVIEW_OPTIONS}
            />
          </>
        }
        empty={
          !cases.data?.items.length ? (
            <EmptyState
              icon={FolderOpen}
              title="No cases yet"
              description="Create a case and upload its documents, or load the synthetic sample cases with `uv run python scripts/seed.py`."
              action={
                <Button asChild>
                  <Link to="/cases/new">
                    <FilePlus2 /> New case
                  </Link>
                </Button>
              }
            />
          ) : undefined
        }
      />
      {capped && (
        <p className={cn('text-muted-foreground mt-2 text-xs')}>
          Showing the newest {cases.data?.items.length} of {total} cases.
        </p>
      )}
    </>
  )
}
