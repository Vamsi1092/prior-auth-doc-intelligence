import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, call } from '../client'
import { keys } from '../keys'
import { markRunSettling } from './runs'
import type { ResumeCreate, ReviewCreate } from '../types'

/** GET /runs/{id}/reviews -> actions + effective findings + open items. */
export function useRunReviews(runId: string | undefined) {
  return useQuery({
    queryKey: keys.runs.reviews(runId ?? ''),
    enabled: !!runId,
    queryFn: () =>
      call(api.GET('/runs/{run_id}/reviews', { params: { path: { run_id: runId! } } })),
  })
}

/**
 * POST /findings/{id}/reviews. `event_key` is client-generated: reuse it to retry safely
 * (use `newKey('review')` once per user intent, not per attempt).
 */
export function useCreateReview(runId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (vars: { findingId: string; body: ReviewCreate }) =>
      call(
        api.POST('/findings/{finding_id}/reviews', {
          params: { path: { finding_id: vars.findingId } },
          body: vars.body,
        }),
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.runs.reviews(runId) })
      void qc.invalidateQueries({ queryKey: keys.runs.detail(runId) })
    },
  })
}

/** POST /runs/{id}/resume (202). intent: finalize | cancel. Reuse idempotency_key to retry. */
export function useResumeRun(runId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: ResumeCreate) =>
      call(api.POST('/runs/{run_id}/resume', { params: { path: { run_id: runId } }, body })),
    onSuccess: () => {
      // The worker finishes asynchronously: useRun keeps polling until the status settles.
      markRunSettling(runId)
      void qc.invalidateQueries({ queryKey: keys.runs.all })
      void qc.invalidateQueries({ queryKey: keys.cases.all })
      void qc.invalidateQueries({ queryKey: keys.stats })
    },
  })
}
