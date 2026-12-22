import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { RunsPage } from '@/pages/runs'
import { server } from '@/test/server'
import { renderRoutes } from '@/test/render'
import { CASE_ID, RUN2, runItems } from '@/test/runsFixtures'

const routes = [
  { path: '/runs', element: <RunsPage /> },
  { path: '/cases/:caseId', element: <div>workspace page</div> },
]

function mockRuns(seen: URLSearchParams[] = []) {
  server.use(
    http.get('*/api/runs', ({ request }) => {
      const q = new URL(request.url).searchParams
      seen.push(q)
      const status = q.get('status')
      const items = status ? runItems.filter((r) => r.status === status) : runItems
      return HttpResponse.json({ items, total: items.length, limit: 100, offset: 0 })
    }),
  )
  return seen
}

describe('RunsPage', () => {
  it('lists runs with status, review, stage, mode/model, error code', async () => {
    mockRuns()
    renderRoutes(routes, ['/runs'])
    const rows = await screen.findAllByRole('row')
    const failed = rows.find((r) => within(r).queryByText('PROVIDER_UNAVAILABLE'))!
    expect(within(failed).getByText('Failed')).toBeInTheDocument()
    expect(within(failed).getByText('claude-test')).toBeInTheDocument()
    expect(within(failed).getByText('extract_facts')).toBeInTheDocument()
    expect(within(failed).getByText('3.0 s')).toBeInTheDocument()
    const waiting = rows.find((r) => within(r).queryByText('Awaiting review'))!
    expect(within(waiting).getByText('demo-fixtures')).toBeInTheDocument()
    expect(screen.getByText('2 runs.')).toBeInTheDocument()
  })

  it('sends the status filter from the URL to the API', async () => {
    const seen = mockRuns()
    renderRoutes(routes, ['/runs?status=failed'])
    expect(await screen.findByText('PROVIDER_UNAVAILABLE')).toBeInTheDocument()
    expect(screen.queryByText('Awaiting review', { selector: 'span *, span' })).toBeNull()
    expect(seen.at(-1)?.get('status')).toBe('failed')
    expect(screen.getByText('1 run matching the filters.')).toBeInTheDocument()
  })

  it('opens the run in its case workspace on row click', async () => {
    mockRuns()
    const { router } = renderRoutes(routes, ['/runs'])
    const row = (await screen.findAllByText('SYN-0001'))[0]!.closest('tr')!
    await userEvent.click(row)
    await waitFor(() => expect(router.state.location.pathname).toBe(`/cases/${CASE_ID}`))
    expect(router.state.location.search).toBe(`?run=${RUN2}`)
  })

  it('shows the API error with retry', async () => {
    server.use(
      http.get('*/api/runs', () =>
        HttpResponse.json({ error: { code: 'internal_error', message: 'boom' } }, { status: 500 }),
      ),
    )
    renderRoutes(routes, ['/runs'])
    expect(await screen.findByText('boom')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /try again/i })).toBeInTheDocument()
  })
})
