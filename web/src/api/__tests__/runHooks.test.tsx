import type { ReactNode } from 'react'
import { renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { server } from '@/test/server'
import { CASE_ID, RUN_ID, runDetail, runSummary } from '@/pages/workspace/__tests__/fixtures'
import { useCaseRuns, useResumeRun, useRun } from '../hooks'

function setup() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 }, mutations: { retry: false } },
  })
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  )
  return { client, wrapper }
}

const awaiting = { ...runDetail, status: 'awaiting_review' as const }
const completed = { ...runDetail, status: 'completed' as const }

describe('run hooks', () => {
  it('refreshes the case runs list when a run changes status', async () => {
    const { wrapper } = setup()
    let current: typeof runDetail = awaiting
    server.use(
      http.get(`*/api/runs/${RUN_ID}`, () => HttpResponse.json(current)),
      http.get(`*/api/cases/${CASE_ID}/runs`, () => HttpResponse.json([runSummary(current)])),
    )
    const { result } = renderHook(() => ({ run: useRun(RUN_ID), runs: useCaseRuns(CASE_ID) }), {
      wrapper,
    })
    await waitFor(() => expect(result.current.runs.data?.[0]?.status).toBe('awaiting_review'))
    await waitFor(() => expect(result.current.run.data?.status).toBe('awaiting_review'))
    current = completed
    await result.current.run.refetch()
    await waitFor(() => expect(result.current.runs.data?.[0]?.status).toBe('completed'))
  })

  it('keeps polling after resume until the run leaves awaiting_review, then stops', async () => {
    const { wrapper } = setup()
    let gets = 0
    server.use(
      http.get(`*/api/runs/${RUN_ID}`, () => {
        gets += 1
        return HttpResponse.json(gets >= 3 ? completed : awaiting)
      }),
      http.post(`*/api/runs/${RUN_ID}/resume`, () =>
        HttpResponse.json(
          { run_id: RUN_ID, job_id: 'j', intent: 'finalize', cutoff_seq: 0, created: true },
          { status: 202 },
        ),
      ),
    )
    const { result } = renderHook(() => ({ run: useRun(RUN_ID), resume: useResumeRun(RUN_ID) }), {
      wrapper,
    })
    await waitFor(() => expect(result.current.run.data?.status).toBe('awaiting_review'))
    // Not polling yet: awaiting_review is a resting state.
    await new Promise((r) => setTimeout(r, 2300))
    const before = gets
    expect(before).toBe(1)
    await result.current.resume.mutateAsync({ intent: 'finalize', idempotency_key: 'k' })
    await waitFor(() => expect(result.current.run.data?.status).toBe('completed'), {
      timeout: 9000,
    })
    const settled = gets
    await new Promise((r) => setTimeout(r, 2500))
    expect(gets).toBe(settled)
  }, 20_000)
})
