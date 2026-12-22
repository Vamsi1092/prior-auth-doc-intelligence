import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { FilePlus2, FolderOpen, Play, SearchX } from 'lucide-react'
import { useNavigate, useParams, useSearchParams } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import {
  isApiError,
  keys,
  useCase,
  useCaseDocuments,
  useCaseRuns,
  usePolicyVersion,
  useResumeRun,
  useRun,
  useRunReviews,
  useStartRun,
  type EvidenceOut,
} from '@/api'
import { EmptyState, ErrorState, PageSkeleton } from '@/components'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { newKey } from '@/lib/ids'
import { isRunActive, statusMeta } from '@/lib/status'
import { AddDocumentsDialog } from '@/components/workspace/AddDocumentsDialog'
import { Checklist } from '@/components/workspace/Checklist'
import { readCompleteness } from '@/components/workspace/completeness'
import { DocumentViewer, type ViewerTarget } from '@/components/workspace/DocumentViewer'
import { FindingDetail } from '@/components/workspace/FindingDetail'
import { GuardedButton } from '@/components/workspace/GuardedButton'
import {
  buildChecklist,
  defaultSelection,
  findItem,
  flattenChecklist,
  leafCounts,
  leavesOf,
  parseFilter,
  type ChecklistFilter,
  type ChecklistItem,
} from '@/components/workspace/model'
import { CancelRunDialog, FinishReviewDialog } from '@/components/workspace/ReviewDialogs'
import { useReviewer } from '@/components/workspace/reviewer'
import { RunContextBar } from '@/components/workspace/RunContextBar'
import { SummaryStrip } from '@/components/workspace/SummaryStrip'
import { WorkspaceHeader } from '@/components/workspace/WorkspaceHeader'

const errText = (e: unknown) => (isApiError(e) ? `${e.message} (${e.code})` : 'Unexpected error')

/** Case workspace: header, run context, summary, checklist + finding detail, review, finish. */
export function WorkspacePage() {
  const { caseId } = useParams()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()

  const caseQ = useCase(caseId)
  const docsQ = useCaseDocuments(caseId)
  const runsQ = useCaseRuns(caseId)

  const runs = useMemo(() => runsQ.data ?? [], [runsQ.data])
  const latestRunId = runs[0]?.id
  const runParam = params.get('run')
  const selectedRunId =
    runParam && (runs.some((r) => r.id === runParam) || runsQ.isFetching) ? runParam : latestRunId

  const runQ = useRun(selectedRunId)
  const run = runQ.data && runQ.data.id === selectedRunId ? runQ.data : undefined
  const hasFindings = !!run?.findings?.length
  const reviewsQ = useRunReviews(hasFindings ? run?.id : undefined)
  const policyQ = usePolicyVersion(run?.policy_version_id)

  const [reviewer, setReviewer] = useReviewer()
  const [reviewerInvalid, setReviewerInvalid] = useState(false)
  const [addOpen, setAddOpen] = useState(false)
  const [finishOpen, setFinishOpen] = useState(false)
  const [cancelOpen, setCancelOpen] = useState(false)
  const [viewer, setViewer] = useState<{ open: boolean; target: ViewerTarget | null }>({
    open: false,
    target: null,
  })
  const [collapsedOverride, setCollapsedOverride] = useState<Record<string, boolean>>({})
  /** Set once a finalize/cancel was accepted: we keep polling until the run settles. */
  const [resuming, setResuming] = useState<{ runId: string; intent: 'finalize' | 'cancel' } | null>(
    null,
  )
  const detailRef = useRef<HTMLDivElement>(null)
  const startKey = useRef<string | null>(null)
  const resumeKeys = useRef(new Map<string, string>())

  const startRun = useStartRun(caseId ?? '')
  const resume = useResumeRun(selectedRunId ?? '')

  /* ---------------------------------- URL state ---------------------------------- */
  const setParam = useCallback(
    (key: string, value: string | null) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          if (value) next.set(key, value)
          else next.delete(key)
          return next
        },
        { replace: true },
      )
    },
    [setParams],
  )
  const filter: ChecklistFilter = parseFilter(params.get('f'))

  /* ---------------------------------- view model ---------------------------------- */
  const roots = useMemo(
    () =>
      run?.findings?.length
        ? buildChecklist(policyQ.data?.requirements, run.findings, reviewsQ.data?.findings)
        : [],
    [run?.findings, policyQ.data, reviewsQ.data],
  )
  const leaves = useMemo(() => leavesOf(roots), [roots])
  const counts = useMemo(() => leafCounts(leaves), [leaves])
  const openItems = useMemo(() => leaves.filter((l) => l.openItem), [leaves])
  const reviewedCount = leaves.filter((l) => l.marker !== 'not_reviewed').length

  const reqParam = params.get('req')
  const selectedItem: ChecklistItem | undefined =
    findItem(roots, reqParam) ?? findItem(roots, defaultSelection(leaves))
  const selectedKey = selectedItem?.key

  const isCollapsed = useCallback(
    (item: ChecklistItem) => {
      if (item.key in collapsedOverride) return !!collapsedOverride[item.key]
      // Not-applicable branches start collapsed, unless the selection lives inside them.
      const containsSelection = (i: ChecklistItem): boolean =>
        i.key === selectedKey || i.children.some(containsSelection)
      return item.status === 'not_applicable' && !containsSelection(item)
    },
    [collapsedOverride, selectedKey],
  )
  const rows = useMemo(
    () => flattenChecklist(roots, filter, isCollapsed),
    [roots, filter, isCollapsed],
  )

  const completeness = readCompleteness(run)
  const awaitingReview = run?.status === 'awaiting_review'
  const canReview = awaitingReview && !resuming

  /* ---------------------------------- actions ---------------------------------- */
  const onSelect = useCallback((key: string) => setParam('req', key), [setParam])

  const openDocuments = (documentId?: string) => {
    const docs = docsQ.data ?? []
    const id =
      documentId ?? docs.find((d) => d.processing_status === 'processed')?.id ?? docs[0]?.id
    if (!id) return
    setViewer({ open: true, target: { documentId: id } })
  }

  const onViewEvidence = (item: ChecklistItem, e: EvidenceOut) => {
    if (!e.document_id) return
    const citations = item.finding.evidence
      .filter((x) => x.document_id === e.document_id && x.segment_id)
      .map((x) => ({
        segmentId: x.segment_id as string,
        start: x.char_start,
        end: x.char_end,
        quote: x.quote,
        ref: x.ref,
      }))
    setViewer({
      open: true,
      target: {
        documentId: e.document_id,
        focusSegmentId: e.segment_id,
        citations,
        citedBy: item.key,
      },
    })
  }

  const onStart = async () => {
    startKey.current ??= newKey('run')
    try {
      const created = await startRun.mutateAsync(startKey.current)
      startKey.current = null
      setParam('run', created.run_id)
      setParam('req', null)
      toast.success(created.created ? 'Analysis queued' : 'An identical request already exists', {
        description: created.created
          ? 'The worker will pick it up. Progress shows below.'
          : 'Showing the existing run.',
      })
    } catch (e) {
      toast.error('Analysis was not started', { description: errText(e) })
    }
  }

  const resumeWith = async (intent: 'finalize' | 'cancel') => {
    if (!run) return
    const k = `${run.id}:${intent}`
    // One key per intent per run, kept across retries (and after success) so it never duplicates.
    if (!resumeKeys.current.has(k)) resumeKeys.current.set(k, newKey(intent))
    try {
      await resume.mutateAsync({
        intent,
        idempotency_key: resumeKeys.current.get(k)!,
        requested_by: reviewer.trim() || null,
      })
      setResuming({ runId: run.id, intent })
      toast.info(intent === 'finalize' ? 'Finishing review…' : 'Cancelling run…', {
        description: 'The worker is processing your request.',
      })
    } catch (e) {
      toast.error(
        intent === 'finalize' ? 'Could not finish the review' : 'Could not cancel the run',
        {
          description: errText(e),
        },
      )
      throw e
    }
  }

  // After finalize/cancel is accepted the run may stay "awaiting_review" for a moment: keep
  // polling until it settles, then confirm to the user.
  useEffect(() => {
    if (!resuming || !run || run.id !== resuming.runId) return
    if (run.status === 'completed' || run.status === 'cancelled' || run.status === 'failed') {
      if (run.status === 'completed') {
        toast.success('Review finished', {
          description: 'The reviewed report is ready.',
          action: { label: 'Open report', onClick: () => void navigate(`/runs/${run.id}/report`) },
        })
      } else if (run.status === 'cancelled') {
        toast.success('Run cancelled')
      } else {
        toast.error('The run failed while finishing', { description: run.error_code ?? undefined })
      }
      setResuming(null)
      return
    }
    const t = setInterval(
      () => void qc.invalidateQueries({ queryKey: keys.runs.detail(run.id) }),
      2000,
    )
    return () => clearInterval(t)
  }, [resuming, run, qc, navigate])

  useEffect(() => {
    if (reviewer.trim()) setReviewerInvalid(false)
  }, [reviewer])

  const onReviewerMissing = () => {
    setReviewerInvalid(true)
    document.getElementById('reviewer-ref')?.focus()
  }

  /* ---------------------------------- render ---------------------------------- */
  if (caseQ.isLoading) return <PageSkeleton />
  if (caseQ.error || !caseQ.data) {
    return (
      <Card>
        <ErrorState
          error={caseQ.error}
          title="Could not load the case"
          onRetry={() => void caseQ.refetch()}
        />
      </Card>
    )
  }
  const caseData = caseQ.data
  const documents = docsQ.data ?? []
  const policy = caseData.policy_version
  const latest = runs[0]

  const startBlockedReason =
    latest && isRunActive(latest.status)
      ? 'An analysis is already in progress for this case.'
      : policy.review_status !== 'confirmed'
        ? `Policy ${policy.policy_number} v${policy.version} is ${policy.review_status}, not confirmed. Confirm it on the Policies page first.`
        : caseData.scope_status !== 'supported'
          ? 'The selected pathway is outside the policy scope, so analysis cannot run.'
          : caseData.document_counts.total === 0
            ? 'Add at least one document before starting an analysis.'
            : null

  const reportRunId =
    run?.status === 'completed' ? run.id : runs.find((r) => r.status === 'completed')?.id

  const header = (
    <WorkspaceHeader
      caseData={caseData}
      reportRunId={reportRunId}
      startBlockedReason={startBlockedReason}
      starting={startRun.isPending}
      onStart={() => void onStart()}
      onAddDocuments={() => setAddOpen(true)}
    />
  )
  const dialogs = (
    <>
      <AddDocumentsDialog open={addOpen} onOpenChange={setAddOpen} caseId={caseData.id} />
      <DocumentViewer
        open={viewer.open}
        onOpenChange={(open) => setViewer((v) => ({ ...v, open }))}
        documents={documents}
        target={viewer.target}
        onTargetChange={(documentId) => setViewer((v) => ({ ...v, target: { documentId } }))}
        warnings={completeness.warnings}
      />
    </>
  )

  if (runsQ.isLoading || (selectedRunId && runQ.isLoading)) {
    return (
      <>
        {header}
        <div role="status" aria-label="Loading workspace" className="space-y-4">
          <Skeleton className="h-14 w-full rounded-xl" />
          <Skeleton className="h-20 w-full rounded-xl" />
          <div className="grid gap-4 lg:grid-cols-[2fr_3fr]">
            <Skeleton className="h-96 rounded-xl" />
            <Skeleton className="h-96 rounded-xl" />
          </div>
        </div>
        {dialogs}
      </>
    )
  }

  if (runsQ.error) {
    return (
      <>
        {header}
        <Card>
          <ErrorState
            error={runsQ.error}
            title="Could not load runs"
            onRetry={() => void runsQ.refetch()}
          />
        </Card>
        {dialogs}
      </>
    )
  }

  if (runs.length === 0) {
    const noDocs = caseData.document_counts.total === 0
    return (
      <>
        {header}
        <Card>
          {noDocs ? (
            <EmptyState
              icon={FolderOpen}
              title="No documents yet"
              description="Upload the case documents (PDF or text). The analysis reads them, cites exact quotes and checks each requirement."
              action={
                <GuardedButton onClick={() => setAddOpen(true)}>
                  <FilePlus2 /> Add documents
                </GuardedButton>
              }
            />
          ) : (
            <EmptyState
              icon={Play}
              title="No analysis yet"
              description={`${caseData.document_counts.total} document${caseData.document_counts.total === 1 ? ' is' : 's are'} ready. Start an analysis to check them against the policy.`}
              action={
                <GuardedButton blockedReason={startBlockedReason} onClick={() => void onStart()}>
                  <Play /> Start analysis
                </GuardedButton>
              }
            />
          )}
        </Card>
        {dialogs}
      </>
    )
  }

  return (
    <>
      {header}
      <div className="space-y-4">
        <RunContextBar
          runs={runs}
          selectedRunId={selectedRunId}
          latestRunId={latestRunId}
          onSelectRun={(id) => {
            setParams(
              (prev) => {
                const next = new URLSearchParams(prev)
                next.set('run', id)
                next.delete('req')
                return next
              },
              { replace: true },
            )
          }}
          run={run}
          reviewer={reviewer}
          onReviewerChange={setReviewer}
          reviewerInvalid={reviewerInvalid}
          awaitingReview={!!awaitingReview}
          busy={resuming?.intent ?? null}
          progress={{ reviewed: reviewedCount, total: leaves.length, open: openItems.length }}
          onFinish={() => setFinishOpen(true)}
          onCancel={() => setCancelOpen(true)}
          onGoToLatest={() => {
            setParam('run', null)
            setParam('req', null)
          }}
        />

        {runQ.error && !run && (
          <Card>
            <ErrorState
              error={runQ.error}
              title="Could not load the run"
              onRetry={() => void runQ.refetch()}
            />
          </Card>
        )}

        {run && hasFindings && (
          <>
            <SummaryStrip
              counts={counts}
              totalLeaves={leaves.length}
              openCount={openItems.length}
              reviewedCount={reviewedCount}
              showReview={run.status !== 'failed'}
              filter={filter}
              onFilter={(f) => setParam('f', f === 'all' ? null : f)}
              documents={caseData.document_counts}
              onOpenDocuments={openDocuments}
              completeness={completeness}
            />

            <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
              {policyQ.isLoading ? (
                <Skeleton
                  className="h-96 rounded-xl"
                  role="status"
                  aria-label="Loading checklist"
                />
              ) : (
                <Checklist
                  rows={rows}
                  selectedKey={selectedKey}
                  onSelect={onSelect}
                  onActivate={() => {
                    detailRef.current?.focus()
                    detailRef.current?.scrollIntoView({ block: 'start', behavior: 'smooth' })
                  }}
                  onToggleSection={(item) =>
                    setCollapsedOverride((c) => ({ ...c, [item.key]: !isCollapsed(item) }))
                  }
                  filter={filter}
                  onFilter={(f) => setParam('f', f === 'all' ? null : f)}
                  counts={counts}
                  totalLeaves={leaves.length}
                  openCount={openItems.length}
                  className="max-h-[28rem] lg:sticky lg:top-[4.5rem] lg:max-h-[calc(100vh-8rem)]"
                />
              )}
              <FindingDetail
                ref={detailRef}
                item={selectedItem}
                run={run}
                actions={reviewsQ.data?.actions ?? []}
                canReview={!!canReview}
                reviewer={reviewer}
                onReviewerMissing={onReviewerMissing}
                onViewEvidence={onViewEvidence}
                onSelectKey={onSelect}
              />
            </div>
          </>
        )}

        {run && !hasFindings && isRunActive(run.status) && (
          <Card className="px-5 py-10">
            <div
              role="status"
              aria-label="Waiting for findings"
              className="mx-auto max-w-md space-y-3 text-center"
            >
              <p className="text-sm font-semibold">Findings will appear here</p>
              <p className="text-muted-foreground text-[13px]">
                The checklist, evidence and review tools unlock when the analysis has saved its
                findings. This page updates by itself.
              </p>
              <Skeleton className="mx-auto h-3 w-3/4" />
              <Skeleton className="mx-auto h-3 w-1/2" />
            </div>
          </Card>
        )}

        {run && !hasFindings && !isRunActive(run.status) && (
          <Card>
            <EmptyState
              icon={SearchX}
              title="This run produced no findings"
              description={
                run.status === 'failed'
                  ? 'The run stopped before findings were saved. See the error above, fix the cause and start a new analysis.'
                  : `The run is ${statusMeta('run', run.status).label.toLowerCase()} and has no findings to show.`
              }
            />
          </Card>
        )}
      </div>

      <FinishReviewDialog
        open={finishOpen}
        onOpenChange={setFinishOpen}
        openItems={openItems}
        totalLeaves={leaves.length}
        reviewedCount={reviewedCount}
        reviewer={reviewer.trim()}
        onConfirm={() => resumeWith('finalize')}
      />
      <CancelRunDialog
        open={cancelOpen}
        onOpenChange={setCancelOpen}
        onConfirm={() => resumeWith('cancel')}
      />
      {dialogs}
    </>
  )
}
