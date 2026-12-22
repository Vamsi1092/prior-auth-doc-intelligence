import {
  keepPreviousData,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
  type QueryClient,
} from '@tanstack/react-query'
import { isRunActive } from '@/lib/status'
import { api, call } from '../client'
import { keys } from '../keys'
import type { RunReviewStatus, RunStatus } from '../types'

/** GET /cases/{id}/runs (newest first). Polls while the newest run is in flight. */
export function useCaseRuns(caseId: string | undefined) {
  return useQuery({
    queryKey: keys.cases.runs(caseId ?? ''),
    enabled: !!caseId,
    queryFn: () =>
      call(api.GET('/cases/{case_id}/runs', { params: { path: { case_id: caseId! } } })),
    refetchInterval: (q) => (isRunActive(q.state.data?.[0]?.status) ? 2000 : false),
  })
}

const POLL_MS = 2000
/** How long a run may stay `awaiting_review` after an accepted resume before we stop polling. */
const SETTLE_TIMEOUT_MS = 120_000
/** Runs whose resume (finalize/cancel) was accepted, mapped to the time we give up waiting. */
const settling = new Map<string, number>()

/** Called by `useResumeRun` on 202: keep polling the run until it leaves `awaiting_review`. */
export function markRunSettling(runId: string) {
  settling.set(runId, Date.now() + SETTLE_TIMEOUT_MS)
}

function isSettling(runId: string, status: string | undefined) {
  const until = settling.get(runId)
  if (until === undefined) return false
  if (status !== 'awaiting_review' || Date.now() > until) {
    settling.delete(runId)
    return false
  }
  return true
}

/**
 * GET /runs/{id} -> RunDetail (stages, manifest, facts, findings with evidence).
 * Polls every 2s while queued / running / finalizing, and while an accepted resume is settling
 * (status still awaiting_review); stops at awaiting_review otherwise, or any terminal status.
 * When the status changes, every summary that shows it (case runs, cases, stats, runs lists)
 * is invalidated so the whole UI stays consistent.
 */
export function useRun(runId: string | undefined) {
  const qc = useQueryClient()
  return useQuery({
    queryKey: keys.runs.detail(runId ?? ''),
    enabled: !!runId,
    queryFn: async () => {
      const key = keys.runs.detail(runId!)
      const prev = qc.getQueryData<{ status: string }>(key)
      const next = await call(api.GET('/runs/{run_id}', { params: { path: { run_id: runId! } } }))
      if (prev && prev.status !== next.status) invalidateRunSummaries(qc, next.case_id)
      return next
    },
    refetchInterval: (q) =>
      isRunActive(q.state.data?.status) || isSettling(runId ?? '', q.state.data?.status)
        ? POLL_MS
        : false,
  })
}

/** Invalidate every summary derived from run state (not run detail queries: no refetch loop). */
export function invalidateRunSummaries(qc: QueryClient, caseId?: string) {
  if (caseId) void qc.invalidateQueries({ queryKey: keys.cases.runs(caseId) })
  void qc.invalidateQueries({ queryKey: keys.cases.all })
  void qc.invalidateQueries({ queryKey: keys.stats })
  void qc.invalidateQueries({ queryKey: ['runs', 'list'] })
}

/** POST /cases/{id}/runs (202). Pass an idempotency key so retries do not create two runs. */
export function useStartRun(caseId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (idempotencyKey?: string) =>
      call(
        api.POST('/cases/{case_id}/runs', {
          params: { path: { case_id: caseId } },
          body: idempotencyKey ? { idempotency_key: idempotencyKey } : {},
        }),
      ),
    onSuccess: () => {
      invalidateRunSummaries(qc, caseId)
    },
  })
}

export interface RunsParams {
  limit?: number
  offset?: number
  status?: string
  review_status?: string
  case_id?: string
}

/** GET /runs -> runs across cases, newest first (paged; filters are server-side). */
export function useRuns(p: RunsParams = {}) {
  const query = {
    limit: p.limit ?? 100,
    offset: p.offset ?? 0,
    ...(p.status ? { status: p.status as RunStatus } : {}),
    ...(p.review_status ? { review_status: p.review_status as RunReviewStatus } : {}),
    ...(p.case_id ? { case_id: p.case_id } : {}),
  }
  return useQuery({
    queryKey: keys.runs.list(query),
    queryFn: () => call(api.GET('/runs', { params: { query } })),
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (q.state.data?.items.some((r) => isRunActive(r.status)) ? 3000 : false),
  })
}

/**
 * A case's runs (summaries, newest first) plus each run's detail (manifest, stage events,
 * usage) for the history timeline. Detail queries share the `useRun` cache entries.
 */
export function useCaseRunDetails(caseId: string | undefined) {
  const list = useCaseRuns(caseId)
  const details = useQueries({
    queries: (list.data ?? []).map((r) => ({
      queryKey: keys.runs.detail(r.id),
      queryFn: () => call(api.GET('/runs/{run_id}', { params: { path: { run_id: r.id } } })),
      refetchInterval: (q: { state: { data?: { status?: string } } }) =>
        isRunActive(q.state.data?.status) ? 2000 : false,
    })),
  })
  return { list, details }
}
