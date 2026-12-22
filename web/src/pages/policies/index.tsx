import { useMemo, useState } from 'react'
import type { ColumnDef } from '@tanstack/react-table'
import { ArrowLeft, FileText, Scale } from 'lucide-react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import {
  usePolicyVersion,
  usePolicyVersions,
  type PolicyVersionDetail,
  type PolicyVersionSummary,
} from '@/api'
import {
  CopyableId,
  DataTable,
  EmptyState,
  ErrorState,
  FilterSelect,
  PageHeader,
  PageSkeleton,
  StatusBadge,
  Timestamp,
  type FilterOption,
} from '@/components'
import { ConfirmationPanel } from '@/components/policies/ConfirmationPanel'
import { ComparePanel } from '@/components/policies/ComparePanel'
import { ModeBadge } from '@/components/policies/ModeBadge'
import { RequirementTree } from '@/components/policies/RequirementTree'
import { diffRequirements } from '@/components/policies/rules'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { useCrumb } from '@/lib/breadcrumbs'
import { pathwayLabel, procedureLabel } from '@/lib/labels'
import { STATUS_META, statusMeta } from '@/lib/status'

const STATUS_OPTIONS: FilterOption[] = Object.keys(STATUS_META.policy).map((v) => ({
  value: v,
  label: statusMeta('policy', v).label,
}))

/** "Reviewed by / at" come only on the detail endpoint, so each row reads its (cached) detail. */
function ReviewedBy({ id, field }: { id: string; field: 'by' | 'at' }) {
  const { data, isLoading } = usePolicyVersion(id)
  if (isLoading) return <span className="text-muted-foreground">…</span>
  if (!data?.reviewer_ref) return <span className="text-muted-foreground">—</span>
  return field === 'by' ? (
    <span className="font-mono text-xs">{data.reviewer_ref}</span>
  ) : (
    <Timestamp value={data.reviewed_at} />
  )
}

export function PoliciesPage() {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const statusFilter = params.get('status') ?? ''
  const versions = usePolicyVersions()

  const setStatus = (value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set('status', value)
    else next.delete('status')
    setParams(next, { replace: true })
  }

  const rows = useMemo(
    () => (versions.data ?? []).filter((v) => !statusFilter || v.review_status === statusFilter),
    [versions.data, statusFilter],
  )

  const columns = useMemo<ColumnDef<PolicyVersionSummary>[]>(
    () => [
      {
        id: 'number',
        accessorFn: (v) => `${v.policy_number} ${v.payer}`,
        header: 'Policy',
        meta: { label: 'Payer and policy number' },
        cell: ({ row }) => (
          <div className="space-y-0.5">
            <Link
              to={`/policies/${row.original.id}`}
              onClick={(e) => e.stopPropagation()}
              className="text-primary font-mono text-xs font-medium hover:underline"
            >
              {row.original.policy_number}
            </Link>
            <p className="text-muted-foreground text-xs">{row.original.payer}</p>
          </div>
        ),
      },
      {
        id: 'version',
        accessorFn: (v) => v.version,
        header: 'Version',
        meta: { label: 'Version', className: 'text-right' },
        cell: ({ getValue }) => (
          <span className="tabular font-medium">v{getValue() as number}</span>
        ),
      },
      {
        id: 'title',
        accessorFn: (v) => v.title,
        header: 'Title',
        meta: { label: 'Title', className: 'max-w-64 whitespace-normal' },
        cell: ({ getValue }) => <span className="font-medium">{getValue() as string}</span>,
      },
      {
        id: 'mode',
        accessorFn: (v) => v.mode,
        header: 'Mode',
        meta: { label: 'Mode', className: 'hidden md:table-cell' },
        cell: ({ row }) => <ModeBadge mode={row.original.mode} />,
      },
      {
        id: 'status',
        accessorFn: (v) => v.review_status,
        header: 'Status',
        meta: { label: 'Review status' },
        cell: ({ row }) => <StatusBadge kind="policy" value={row.original.review_status} />,
      },
      {
        id: 'hash',
        accessorFn: (v) => v.config_hash,
        header: 'Config hash',
        meta: { label: 'Config hash', className: 'hidden xl:table-cell' },
        enableSorting: false,
        cell: ({ row }) => (
          <CopyableId value={row.original.config_hash} chars={8} label="Config hash" />
        ),
      },
      {
        id: 'reviewer',
        header: 'Reviewed by',
        meta: { label: 'Reviewed by', className: 'hidden lg:table-cell' },
        enableSorting: false,
        cell: ({ row }) => <ReviewedBy id={row.original.id} field="by" />,
      },
      {
        id: 'reviewed_at',
        header: 'Reviewed',
        meta: { label: 'Reviewed at', className: 'text-right' },
        enableSorting: false,
        cell: ({ row }) => <ReviewedBy id={row.original.id} field="at" />,
      },
    ],
    [],
  )

  return (
    <>
      <PageHeader
        title="Policies"
        description="Versioned payer policies. Only versions confirmed by a person can be used to analyse a case; confirmed versions are immutable."
      />
      <DataTable<PolicyVersionSummary>
        caption="Policy versions"
        columns={columns}
        data={rows}
        isLoading={versions.isLoading}
        error={versions.error}
        onRetry={() => void versions.refetch()}
        searchPlaceholder="Search policies…"
        getRowId={(v) => v.id}
        onRowClick={(v) => void navigate(`/policies/${v.id}`)}
        initialSorting={[
          { id: 'number', desc: false },
          { id: 'version', desc: true },
        ]}
        toolbar={
          <FilterSelect
            label="Status"
            value={statusFilter}
            onChange={setStatus}
            options={STATUS_OPTIONS}
          />
        }
        empty={
          !versions.data?.length ? (
            <EmptyState
              icon={Scale}
              title="No policy versions yet"
              description="Load the demo policy with `uv run python scripts/seed.py`, then confirm it here."
            />
          ) : undefined
        }
      />
    </>
  )
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0 space-y-1">
      <dt className="text-muted-foreground text-xs">{label}</dt>
      <dd className="text-[13px] font-medium break-words">{children}</dd>
    </div>
  )
}

function ScopeSummary({ policy }: { policy: PolicyVersionDetail }) {
  const scope = policy.scope as { procedure?: string; supported_pathways?: string[] }
  if (!scope.procedure && !scope.supported_pathways) return <>—</>
  return (
    <span className="flex flex-wrap items-center gap-1.5">
      {scope.procedure && <span>{procedureLabel(scope.procedure)}</span>}
      {(scope.supported_pathways ?? []).map((p) => (
        <span key={p} className="bg-muted rounded border px-1.5 py-0.5 text-xs font-normal">
          {pathwayLabel(p)}
        </span>
      ))}
    </span>
  )
}

export function PolicyDetailPage() {
  const { versionId } = useParams()
  const policy = usePolicyVersion(versionId)
  const all = usePolicyVersions()
  const [baseOverride, setBaseOverride] = useState<string | null>(null)
  useCrumb(policy.data ? `${policy.data.policy_number} v${policy.data.version}` : undefined)

  const siblings = useMemo(
    () =>
      (all.data ?? [])
        .filter(
          (v) =>
            policy.data && v.policy_number === policy.data.policy_number && v.id !== policy.data.id,
        )
        .sort((a, b) => b.version - a.version),
    [all.data, policy.data],
  )
  const defaultBase = useMemo(() => {
    if (!policy.data) return undefined
    return (siblings.find((s) => s.version < policy.data.version) ?? siblings[0])?.id
  }, [siblings, policy.data])
  const baseId =
    baseOverride && siblings.some((s) => s.id === baseOverride) ? baseOverride : defaultBase

  const baseDetail = usePolicyVersion(baseId)
  const changedKeys = useMemo(() => {
    if (!policy.data || !baseDetail.data) return undefined
    return new Set(
      diffRequirements(baseDetail.data.requirements, policy.data.requirements)
        .filter((c) => c.kind !== 'removed')
        .map((c) => c.key),
    )
  }, [policy.data, baseDetail.data])

  if (policy.isLoading) return <PageSkeleton />
  if (policy.error || !policy.data) {
    return (
      <Card>
        <ErrorState
          error={policy.error}
          title="Could not load the policy version"
          onRetry={() => void policy.refetch()}
        />
        <div className="flex justify-center pb-6">
          <Button asChild variant="outline" size="sm">
            <Link to="/policies">
              <ArrowLeft /> All policies
            </Link>
          </Button>
        </div>
      </Card>
    )
  }

  const p = policy.data
  const supported = (p.scope as { supported_pathways?: string[] }).supported_pathways
  const source = p.source_url

  return (
    <>
      <PageHeader
        eyebrow={
          <Link
            to="/policies"
            className="text-muted-foreground hover:text-foreground inline-flex items-center gap-1 text-xs"
          >
            <ArrowLeft className="size-3.5" aria-hidden="true" /> All policies
          </Link>
        }
        title={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-2">
            {p.title}
            <StatusBadge kind="policy" value={p.review_status} />
            <ModeBadge mode={p.mode} />
          </span>
        }
        description={`${p.payer} · ${p.policy_number} · version ${p.version}`}
      />

      {p.mode === 'fictional_demo' && (
        <p className="text-muted-foreground mb-4 flex items-center gap-2 text-[13px]">
          <FileText className="size-4 shrink-0" aria-hidden="true" />
          Fictional demo policy: written for this portfolio demo, not any real payer&apos;s rules.
        </p>
      )}

      <Card className="mb-6">
        <CardContent className="pt-4">
          <dl className="grid grid-cols-2 gap-x-6 gap-y-4 md:grid-cols-3 xl:grid-cols-4">
            <Fact label="Payer">{p.payer}</Fact>
            <Fact label="Policy number">
              <span className="font-mono text-xs">{p.policy_number}</span>
            </Fact>
            <Fact label="Version">v{p.version}</Fact>
            <Fact label="Effective date">
              {p.effective_date ?? (
                <span className="text-muted-foreground font-normal">Not set</span>
              )}
            </Fact>
            <Fact label="Source">
              <span className="font-mono text-xs">{source ?? '—'}</span>
              {p.retrieved_at && (
                <span className="text-muted-foreground block text-xs font-normal">
                  retrieved {p.retrieved_at}
                </span>
              )}
            </Fact>
            <Fact label="Config hash">
              <CopyableId value={p.config_hash} chars={14} label="Config hash" />
            </Fact>
            <Fact label="Source hash">
              <CopyableId value={p.source_hash} chars={14} label="Source hash" />
            </Fact>
            <Fact label="Scope">
              <ScopeSummary policy={p} />
            </Fact>
          </dl>
        </CardContent>
      </Card>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>Requirement tree</CardTitle>
              <CardDescription>
                The documentation checks, in plain language. Groups combine their parts; gates
                choose which section applies to a case.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <RequirementTree
                root={p.requirements}
                supportedPathways={supported}
                changedKeys={changedKeys}
              />
            </CardContent>
          </Card>
          {baseId && siblings.length > 0 && (
            <ComparePanel
              current={p}
              siblings={siblings}
              baseId={baseId}
              onBaseChange={setBaseOverride}
            />
          )}
        </div>
        <div className="space-y-6 lg:sticky lg:top-20">
          <ConfirmationPanel key={`${p.id}-${p.review_status}`} policy={p} />
        </div>
      </div>
    </>
  )
}
