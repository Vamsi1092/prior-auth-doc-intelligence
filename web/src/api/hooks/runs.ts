import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { isRunActive } from '@/lib/status'
import { api, call } from '../client'
import { keys } from '../keys'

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

/**
 * GET /runs/{id} -> RunDetail (stages, manifest, facts, findings with evidence).
 * Polls every 2s while queued / running / finalizing; stops at awaiting_review or terminal.
 */
export function useRun(runId: string | undefined) {
  return useQuery({
    queryKey: keys.runs.detail(runId ?? ''),
    enabled: !!runId,
    queryFn: () => call(api.GET('/runs/{run_id}', { params: { path: { run_id: runId! } } })),
    refetchInterval: (q) => (isRunActive(q.state.data?.status) ? 2000 : false),
  })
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
      void qc.invalidateQueries({ queryKey: keys.cases.runs(caseId) })
      void qc.invalidateQueries({ queryKey: keys.cases.all })
    },
  })
}
