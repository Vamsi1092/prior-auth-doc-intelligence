import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { CasesPage } from '@/pages/CasesPage'
import { server } from '@/test/server'
import { renderRoutes } from '@/test/render'

const routes = [
  { path: '/cases', element: <CasesPage /> },
  { path: '/cases/:caseId', element: <div>workspace page</div> },
  { path: '/cases/new', element: <div>new case page</div> },
]

describe('CasesPage', () => {
  it('lists cases with status chips, document counts and policy version', async () => {
    renderRoutes(routes, ['/cases'])
    expect(await screen.findByText('SYN-0001')).toBeInTheDocument()
    const row = screen.getByText('SYN-0001').closest('tr')!
    expect(within(row).getByText('Awaiting review')).toBeInTheDocument()
    expect(within(row).getByText('Unreviewed')).toBeInTheDocument()
    expect(within(row).getByText('In scope')).toBeInTheDocument()
    expect(within(row).getByText('DHP-RAD-014 v2')).toBeInTheDocument()
    const other = screen.getByText('SYN-0002').closest('tr')!
    expect(within(other).getByText('No run')).toBeInTheDocument()
    expect(within(other).getByText('1 failed')).toBeInTheDocument()
    expect(within(other).getByText('Out of scope')).toBeInTheDocument()
  })

  it('searches by synthetic ref', async () => {
    renderRoutes(routes, ['/cases'])
    await screen.findByText('SYN-0001')
    await userEvent.type(screen.getByRole('searchbox'), 'SYN-0002')
    expect(screen.queryByText('SYN-0001')).not.toBeInTheDocument()
    expect(screen.getByText('SYN-0002')).toBeInTheDocument()
  })

  it('filters by latest run status from the URL', async () => {
    renderRoutes(routes, ['/cases?run=awaiting_review'])
    expect(await screen.findByText('SYN-0001')).toBeInTheDocument()
    expect(screen.queryByText('SYN-0002')).not.toBeInTheDocument()
  })

  it('navigates to the workspace on row click', async () => {
    const { router } = renderRoutes(routes, ['/cases'])
    await userEvent.click((await screen.findByText('SYN-0002')).closest('tr')!)
    await waitFor(() =>
      expect(router.state.location.pathname).toBe('/cases/22222222-2222-4222-8222-222222222222'),
    )
  })

  it('shows the API error code and message with retry', async () => {
    server.use(
      http.get('*/api/cases', () =>
        HttpResponse.json(
          { error: { code: 'database_unavailable', message: 'DB is down' } },
          { status: 503 },
        ),
      ),
    )
    renderRoutes(routes, ['/cases'])
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('DB is down')
    expect(alert).toHaveTextContent('database_unavailable')
    expect(within(alert).getByRole('button', { name: /try again/i })).toBeInTheDocument()
  })

  it('shows the empty state with a New case action', async () => {
    server.use(
      http.get('*/api/cases', () =>
        HttpResponse.json({ items: [], total: 0, limit: 100, offset: 0 }),
      ),
    )
    renderRoutes(routes, ['/cases'])
    expect(await screen.findByText('No cases yet')).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: /new case/i }).length).toBeGreaterThan(0)
  })
})
