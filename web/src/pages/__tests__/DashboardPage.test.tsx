import { screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { DashboardPage } from '@/pages/DashboardPage'
import { health } from '@/test/fixtures'
import { server } from '@/test/server'
import { renderRoutes } from '@/test/render'
import { runItems, stats } from '@/test/runsFixtures'

const routes = [{ path: '/', element: <DashboardPage /> }]

function mock() {
  server.use(
    http.get('*/api/stats', () => HttpResponse.json(stats)),
    http.get('*/api/runs', () =>
      HttpResponse.json({ items: [runItems[0]], total: 1, limit: 6, offset: 0 }),
    ),
  )
}

describe('DashboardPage', () => {
  it('shows exact KPI counts from GET /stats, linked to filtered runs', async () => {
    mock()
    renderRoutes(routes)
    const awaiting = (await screen.findByText('Awaiting review', { selector: 'p' })).closest('a')!
    expect(within(awaiting).getByText('9')).toBeInTheDocument()
    expect(awaiting).toHaveAttribute('href', '/runs?status=awaiting_review')
    const cases = screen.getByText('Cases', { selector: 'p' }).closest('a')!
    expect(within(cases).getByText('128')).toBeInTheDocument()
    expect(within(cases).getByText('10 without a run')).toBeInTheDocument()
    const completed = screen.getByText('Completed', { selector: 'p' }).closest('a')!
    expect(within(completed).getByText('120')).toBeInTheDocument()
    expect(screen.getByText(/Exact counts across all 140 runs and 128 cases/)).toBeInTheDocument()
  })

  it('lists runs that need review and a runs-by-status breakdown', async () => {
    mock()
    renderRoutes(routes)
    const card = (await screen.findByText('Needs review')).closest(
      'div[class*="rounded-xl"]',
    ) as HTMLElement
    expect(await within(card).findByText('SYN-0001')).toBeInTheDocument()
    expect(screen.getByText('Runs by status')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /Completed 120/ })).toBeInTheDocument()
  })

  it('shows the model id in the System card in llm mode only', async () => {
    mock()
    server.use(
      http.get('*/api/health', () =>
        HttpResponse.json({
          ...health,
          execution_mode: 'llm',
          llm_configured: true,
          llm_model: 'claude-test',
        }),
      ),
    )
    renderRoutes(routes)
    expect(await screen.findByText('claude-test')).toBeInTheDocument()
  })

  it('shows an error state with retry when stats fail', async () => {
    mock()
    server.use(
      http.get('*/api/stats', () =>
        HttpResponse.json(
          { error: { code: 'internal_error', message: 'no stats' } },
          { status: 500 },
        ),
      ),
    )
    renderRoutes(routes)
    expect(await screen.findByText('no stats')).toBeInTheDocument()
  })
})
