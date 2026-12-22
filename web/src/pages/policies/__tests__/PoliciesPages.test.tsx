import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { beforeEach, describe, expect, it } from 'vitest'
import { PoliciesPage, PolicyDetailPage } from '@/pages/policies'
import { renderRoutes } from '@/test/render'
import { server } from '@/test/server'
import { v1, v1Detail, v2, v2Detail } from './fixtures'

const routes = [
  { path: '/policies', element: <PoliciesPage /> },
  { path: '/policies/:versionId', element: <PolicyDetailPage /> },
]

let reviews: unknown[] = []
beforeEach(() => {
  reviews = []
  server.use(
    http.get('*/api/policy-versions', () => HttpResponse.json([v2, v1])),
    http.get('*/api/policy-versions/:id', ({ params }) =>
      HttpResponse.json(params.id === v1.id ? v1Detail : v2Detail),
    ),
    http.post('*/api/policy-versions/:id/review', async ({ request, params }) => {
      const body = (await request.json()) as { decision: string; reviewer_ref: string }
      reviews.push({ id: params.id, ...body })
      return HttpResponse.json({
        ...v2Detail,
        review_status: body.decision === 'confirm' ? 'confirmed' : 'rejected',
        reviewer_ref: body.reviewer_ref,
        reviewed_at: '2026-12-22T10:00:00Z',
      })
    }),
  )
})

describe('PoliciesPage', () => {
  it('lists versions with status, mode, hash and reviewer', async () => {
    renderRoutes(routes, ['/policies'])
    const v1Row = (await screen.findByText('v1')).closest('tr')!
    expect(within(v1Row).getByText('Confirmed')).toBeInTheDocument()
    expect(within(v1Row).getByText('Fictional demo')).toBeInTheDocument()
    expect(within(v1Row).getByText('Demo Health Plan (fictional)')).toBeInTheDocument()
    expect(await within(v1Row).findByText('seed:policy-maintainer')).toBeInTheDocument()
    const v2Row = screen.getByText('v2').closest('tr')!
    expect(within(v2Row).getByText('Proposed')).toBeInTheDocument()
  })

  it('opens the detail on row click', async () => {
    const { router } = renderRoutes(routes, ['/policies'])
    await userEvent.click((await screen.findByText('v2')).closest('tr')!)
    await waitFor(() => expect(router.state.location.pathname).toBe(`/policies/${v2.id}`))
  })
})

describe('PolicyDetailPage', () => {
  it('renders ALL / ANY / gate nodes and plain-language leaf rules', async () => {
    renderRoutes(routes, [`/policies/${v1.id}`])
    await screen.findByRole('list', { name: 'Requirement tree' })
    expect(screen.getAllByText('All of').length).toBeGreaterThan(0)
    expect(screen.getByText('Any of')).toBeInTheDocument()
    expect(
      screen.getByText('Applies when pathway is Non-injury persistent pain'),
    ).toBeInTheDocument()
    expect(screen.getByText('Applies when pathway is Acute injury')).toBeInTheDocument()
    expect(screen.getByText('Not analysed in this version')).toBeInTheDocument()
    expect(screen.getByText(/at least 28 days, completed or ongoing/)).toBeInTheDocument()
    expect(screen.getByText(/0 to 60 days before the request date/)).toBeInTheDocument()
    expect(
      screen.getByText('Is there an existing note documenting the duration?'),
    ).toBeInTheDocument()
    // the source locator is shown as stored
    expect(screen.getByText('DHP-RAD-014 §2.2')).toBeInTheDocument()
  })

  it('collapses a group', async () => {
    renderRoutes(routes, [`/policies/${v1.id}`])
    await screen.findByText('Conservative treatment of at least 28 days')
    const toggle = screen.getByRole('button', { name: /Non-injury criteria/ })
    await userEvent.click(toggle)
    expect(screen.queryByText('Conservative treatment of at least 28 days')).not.toBeInTheDocument()
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
  })

  it('shows the immutable state for a confirmed version', async () => {
    renderRoutes(routes, [`/policies/${v1.id}`])
    expect(await screen.findByText('Confirmed and immutable')).toBeInTheDocument()
    expect(screen.getByText('seed:policy-maintainer')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Confirm version' })).not.toBeInTheDocument()
  })

  it('compares with the previous version', async () => {
    renderRoutes(routes, [`/policies/${v2.id}`])
    const list = await screen.findByRole('list', { name: 'Requirement changes' })
    expect(within(list).getByText('NI.4')).toBeInTheDocument()
    expect(within(list).getByText('Window before request (days)')).toBeInTheDocument()
    expect(within(list).getByText('90')).toBeInTheDocument()
  })

  it('requires a reviewer reference before confirming', async () => {
    renderRoutes(routes, [`/policies/${v2.id}`])
    await userEvent.click(await screen.findByRole('button', { name: 'Confirm version' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/reviewer reference/i)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(reviews).toHaveLength(0)
  })

  it('confirms through the dialog and calls the API', async () => {
    renderRoutes(routes, [`/policies/${v2.id}`])
    await userEvent.type(await screen.findByLabelText('Reviewer reference'), 'reviewer:tester')
    await userEvent.click(screen.getByLabelText(/checked every requirement/i))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm version' }))
    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveTextContent(/immutable/i)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Confirm version' }))
    await waitFor(() =>
      expect(reviews).toEqual([
        { id: v2.id, decision: 'confirm', reviewer_ref: 'reviewer:tester' },
      ]),
    )
  })

  it('rejects through the dialog', async () => {
    renderRoutes(routes, [`/policies/${v2.id}`])
    await userEvent.type(await screen.findByLabelText('Reviewer reference'), 'reviewer:tester')
    await userEvent.click(screen.getByRole('button', { name: 'Reject' }))
    const dialog = await screen.findByRole('dialog')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reject version' }))
    await waitFor(() => expect(reviews).toHaveLength(1))
    expect(reviews[0]).toMatchObject({ decision: 'reject' })
  })

  it('shows an error state when the version cannot be loaded', async () => {
    server.use(
      http.get('*/api/policy-versions/:id', () =>
        HttpResponse.json(
          { error: { code: 'not_found', message: 'No such version' } },
          { status: 404 },
        ),
      ),
    )
    renderRoutes(routes, [`/policies/${v2.id}`])
    expect(await screen.findByRole('alert')).toHaveTextContent('No such version')
  })
})
