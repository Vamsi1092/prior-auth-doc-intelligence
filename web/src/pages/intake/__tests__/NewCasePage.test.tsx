import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { beforeEach, describe, expect, it } from 'vitest'
import { NewCasePage } from '@/pages/intake'
import { v1, v1Detail } from '@/pages/policies/__tests__/fixtures'
import { renderRoutes } from '@/test/render'
import { server } from '@/test/server'

const CASE_ID = '44444444-4444-4444-8444-444444444444'
const routes = [
  { path: '/cases/new', element: <NewCasePage /> },
  { path: '/cases/:caseId', element: <div>workspace page</div> },
]

let created: Record<string, unknown>[] = []
let runBodies: unknown[] = []
let uploads = 0

beforeEach(() => {
  created = []
  runBodies = []
  uploads = 0
  server.use(
    http.get('*/api/policy-versions', () => HttpResponse.json([v1])),
    http.get('*/api/policy-versions/:id', () => HttpResponse.json(v1Detail)),
    http.post('*/api/cases', async ({ request }) => {
      const body = (await request.json()) as Record<string, string>
      created.push(body)
      return HttpResponse.json(
        {
          id: CASE_ID,
          ...body,
          scope_status:
            body.selected_pathway === 'non_injury_persistent_pain' ? 'supported' : 'unsupported',
          created_at: '2026-12-22T10:00:00Z',
        },
        { status: 201 },
      )
    }),
    http.get('*/api/cases/:id/documents', () => HttpResponse.json([])),
    // jsdom's FormData cannot be streamed back by undici, so the body is not parsed: the
    // second upload simulates an unreadable scan.
    http.post('*/api/cases/:id/documents', () => {
      uploads += 1
      const bad = uploads === 2
      return HttpResponse.json({
        outcomes: [
          {
            filename: bad ? '03_xray_scan.pdf' : '01_visit.txt',
            outcome: 'accepted',
            document_id: bad ? null : '55555555-5555-4555-8555-555555555555',
            processing_status: bad ? 'failed' : 'processed',
            error_code: bad ? 'FILE_IMAGE_ONLY' : null,
            message: null,
            segment_count: bad ? 0 : 4,
          },
        ],
      })
    }),
    http.post('*/api/cases/:id/runs', async ({ request }) => {
      runBodies.push(await request.json())
      return HttpResponse.json(
        { run_id: 'r1', job_id: 'j1', status: 'queued', created: true },
        { status: 202 },
      )
    }),
  )
})

async function fillDetails(user: ReturnType<typeof userEvent.setup>, pathway = /Non-injury/) {
  await user.type(await screen.findByLabelText('Synthetic patient reference'), 'syn-web-0001')
  await user.click(screen.getByLabelText('Left'))
  await user.click(screen.getByRole('radio', { name: pathway }))
}

describe('NewCasePage', () => {
  it('validates the reference inline, uppercases it and focuses the first error', async () => {
    const user = userEvent.setup()
    renderRoutes(routes, ['/cases/new'])
    const ref = await screen.findByLabelText('Synthetic patient reference')
    await user.type(ref, 'abc')
    expect(ref).toHaveValue('ABC')
    await user.click(screen.getByRole('button', { name: /create case and continue/i }))
    expect(
      await screen.findByText('Must start with SYN- (synthetic data only).'),
    ).toBeInTheDocument()
    expect(screen.getByText('Choose the side stated on the order.')).toBeInTheDocument()
    expect(ref).toHaveFocus()
    expect(ref).toHaveAttribute('aria-invalid', 'true')
    expect(created).toHaveLength(0)
  })

  it('warns before submit when the pathway is outside the policy scope', async () => {
    const user = userEvent.setup()
    renderRoutes(routes, ['/cases/new'])
    await screen.findByLabelText('Synthetic patient reference')
    await user.click(screen.getByRole('radio', { name: /Acute injury/ }))
    expect(await screen.findByTestId('scope-warning')).toHaveTextContent(
      /analysis will be blocked/i,
    )
    await user.click(screen.getByRole('radio', { name: /Non-injury/ }))
    await waitFor(() => expect(screen.queryByTestId('scope-warning')).not.toBeInTheDocument())
    expect(screen.getByTestId('scope-ok')).toBeInTheDocument()
  })

  it('only offers confirmed policy versions', async () => {
    server.use(
      http.get('*/api/policy-versions', () =>
        HttpResponse.json([v1, { ...v1, id: 'x', version: 2, review_status: 'proposed' }]),
      ),
    )
    renderRoutes(routes, ['/cases/new'])
    await screen.findByText('v1')
    expect(screen.queryByText('v2')).not.toBeInTheDocument()
  })

  it('maps server 422 errors onto fields', async () => {
    server.use(
      http.post('*/api/cases', () =>
        HttpResponse.json(
          {
            detail: [
              { loc: ['body', 'synthetic_patient_ref'], msg: 'String should match pattern' },
            ],
          },
          { status: 422 },
        ),
      ),
    )
    const user = userEvent.setup()
    renderRoutes(routes, ['/cases/new'])
    await fillDetails(user)
    await user.click(screen.getByRole('button', { name: /create case and continue/i }))
    expect(await screen.findByText('String should match pattern')).toBeInTheDocument()
  })

  it('walks the steps, keeps data, shows upload outcomes and starts a run', async () => {
    const user = userEvent.setup()
    const { router } = renderRoutes(routes, ['/cases/new'])
    await fillDetails(user)
    await user.click(screen.getByRole('button', { name: /create case and continue/i }))

    await waitFor(() => expect(created).toHaveLength(1))
    expect(created[0]).toMatchObject({
      synthetic_patient_ref: 'SYN-WEB-0001',
      laterality: 'left',
      selected_pathway: 'non_injury_persistent_pain',
      policy_version_id: v1.id,
      procedure: 'knee_mri',
    })

    // step 2: upload one good and one unreadable file
    const input = await screen.findByLabelText('Choose documents to upload')
    await user.upload(input, [
      new File(['note text'], '01_visit.txt', { type: 'text/plain' }),
      new File(['%PDF-1.4'], '03_xray_scan.pdf', { type: 'application/pdf' }),
    ])
    const table = await screen.findByRole('table', { name: 'Upload results' })
    await waitFor(() => expect(within(table).getByText('Processed')).toBeInTheDocument())
    await waitFor(() => expect(within(table).getByText('Failed')).toBeInTheDocument())
    expect(within(table).getByText('Image-only (unreadable)')).toBeInTheDocument()
    expect(within(table).getByText(/OCR is not supported/)).toBeInTheDocument()
    expect(screen.getByText(/1 document could not be used/)).toBeInTheDocument()

    // back to step 1: data preserved and locked
    await user.click(screen.getByRole('button', { name: /back/i }))
    expect(await screen.findByLabelText('Synthetic patient reference')).toHaveValue('SYN-WEB-0001')
    expect(screen.getByLabelText('Synthetic patient reference')).toBeDisabled()
    await user.click(screen.getByRole('button', { name: /continue/i }))

    // results still there
    expect(await screen.findByRole('table', { name: 'Upload results' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /continue to review/i }))

    // step 3
    expect(await screen.findByText('Case created')).toBeInTheDocument()
    expect(screen.getByText('SYN-WEB-0001')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /start analysis now/i }))
    await waitFor(() => expect(router.state.location.pathname).toBe(`/cases/${CASE_ID}`))
    expect(runBodies).toHaveLength(1)
    expect((runBodies[0] as { idempotency_key: string }).idempotency_key).toMatch(/^ui-run-/)
  })

  it('opens the workspace without starting a run', async () => {
    const user = userEvent.setup()
    renderRoutes(routes, ['/cases/new'])
    await fillDetails(user)
    await user.click(screen.getByRole('button', { name: /create case and continue/i }))
    await user.click(await screen.findByRole('button', { name: /skip for now/i }))
    const link = await screen.findByRole('link', { name: /open workspace/i })
    expect(link).toHaveAttribute('href', `/cases/${CASE_ID}`)
    expect(runBodies).toHaveLength(0)
  })

  it('disables starting analysis for an out-of-scope case', async () => {
    const user = userEvent.setup()
    renderRoutes(routes, ['/cases/new'])
    await fillDetails(user, /Acute injury/)
    await user.click(screen.getByRole('button', { name: /create case and continue/i }))
    await user.click(await screen.findByRole('button', { name: /skip for now/i }))
    expect(await screen.findByText('Analysis is blocked for this case')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /start analysis now/i })).toBeDisabled()
  })
})
