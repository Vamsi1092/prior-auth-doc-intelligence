import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { beforeEach, describe, expect, it } from 'vitest'
import { WorkspacePage } from '@/pages/workspace'
import { renderRoutes } from '@/test/render'
import { server } from '@/test/server'
import {
  CASE_ID,
  QUOTE,
  RUN_ID,
  caseDetail,
  mockWorkspace,
  reviewState,
  runDetail,
} from './fixtures'

const routes = [{ path: '/cases/:caseId', element: <WorkspacePage /> }]
const open = (search = '') => renderRoutes(routes, [`/cases/${CASE_ID}${search}`])

const checklist = () => screen.findByRole('list', { name: /requirement checklist/i })

beforeEach(() => {
  localStorage.clear()
})

describe('WorkspacePage checklist', () => {
  it('lists requirements in policy order with leaf counts', async () => {
    mockWorkspace()
    open()
    const list = await checklist()
    const keys = within(list)
      .getAllByRole('button')
      .map((b) => b.getAttribute('data-req-key') ?? b.textContent)
    // Sections show their key in the label; leaves are selectable rows in policy order.
    const leafKeys = keys.filter((k) => /^(NI|AI)\.\d$/.test(k ?? ''))
    expect(leafKeys).toEqual(['NI.1', 'NI.2'])
    expect(within(list).getByText('NI.1')).toBeInTheDocument()
    // Counts cover leaf requirements only (3 leaves: 1 supported, 1 conflicting, 1 n/a).
    expect(screen.getByRole('button', { name: /^Supported: 1 requirements/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^Conflicting: 1 requirements/ })).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /^Not applicable: 1 requirements/ }),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^Open items: 1/ })).toBeInTheDocument()
  })

  it('collapses not-applicable branches by default', async () => {
    mockWorkspace()
    open()
    const list = await checklist()
    expect(within(list).queryByText('Injury event documented')).not.toBeInTheDocument()
    expect(within(list).getByText('Pathway: acute knee injury')).toBeInTheDocument()
  })

  it('selects the first open item by default and syncs selection to the URL', async () => {
    mockWorkspace()
    const { router } = open()
    expect(
      await screen.findByRole('heading', {
        level: 2,
        name: 'Laterality consistent with the order',
      }),
    ).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /NI\.1/ }))
    await waitFor(() => expect(router.state.location.search).toBe('?req=NI.1'))
    expect(
      await screen.findByRole('heading', { level: 2, name: 'Persistent knee symptoms documented' }),
    ).toBeInTheDocument()
  })

  it('moves the selection with j / k and the arrow keys', async () => {
    mockWorkspace()
    const { router } = open('?req=NI.2')
    await checklist()
    await userEvent.keyboard('k')
    await waitFor(() => expect(router.state.location.search).toBe('?req=NI.1'))
    await userEvent.keyboard('j')
    await waitFor(() => expect(router.state.location.search).toBe('?req=NI.2'))
    // Arrow keys work once a row has focus; Enter moves focus to the detail pane.
    await userEvent.keyboard('k')
    await waitFor(() => expect(router.state.location.search).toBe('?req=NI.1'))
    await userEvent.keyboard('{ArrowDown}')
    await waitFor(() => expect(router.state.location.search).toBe('?req=NI.2'))
    await userEvent.keyboard('{Enter}')
    await waitFor(() => expect(screen.getByLabelText('Finding NI.2')).toHaveFocus())
  })

  it('filters to open items', async () => {
    mockWorkspace()
    open()
    const list = await checklist()
    await userEvent.click(screen.getByRole('button', { name: /^Open items\s*1$/ }))
    expect(within(list).queryByText('Persistent knee symptoms documented')).not.toBeInTheDocument()
    expect(within(list).getByText('Laterality consistent with the order')).toBeInTheDocument()
  })
})

describe('WorkspacePage finding detail', () => {
  it('highlights the cited quote inside the segment text and groups evidence', async () => {
    mockWorkspace()
    open('?req=NI.2')
    const card = await screen.findByRole('article', { name: /evidence from 01_office_visit\.txt/i })
    const mark = await within(card).findByText(
      (_, el) => el?.tagName === 'MARK' && el.textContent!.includes(QUOTE),
    )
    expect(mark.tagName).toBe('MARK')
    expect(screen.getByText('Contradicts', { selector: 'h4' })).toBeInTheDocument()
    expect(screen.getByText('Which knee do the notes refer to?')).toBeInTheDocument()
  })

  it('renders calculation details as a readable table with a raw escape hatch', async () => {
    mockWorkspace()
    open('?req=NI.2')
    const table = await screen.findByRole('table', { name: /facts considered/i })
    expect(within(table).getByText('Opposite side to the order')).toBeInTheDocument()
    expect(within(table).getByText('Contradicts')).toBeInTheDocument()
    expect(screen.getByText('Documented side matches the side on the order')).toBeInTheDocument()
    expect(screen.getByText(/raw calculation details/i)).toBeInTheDocument()
  })

  it('opens the document viewer on the cited segment', async () => {
    mockWorkspace()
    open('?req=NI.2')
    await userEvent.click(await screen.findByRole('button', { name: /view in document/i }))
    const dialog = await screen.findByRole('dialog', { name: /document viewer/i })
    expect(await within(dialog).findByText(/cited F5/)).toBeInTheDocument()
    expect(within(dialog).getByText('L knee pain, ongoing since spring')).toBeInTheDocument()
  })
})

describe('WorkspacePage review', () => {
  it('requires a reason for an override and sends nothing until valid', async () => {
    mockWorkspace()
    let posted = 0
    server.use(
      http.post('*/api/findings/:id/reviews', () => {
        posted += 1
        return HttpResponse.json({}, { status: 201 })
      }),
    )
    open('?req=NI.2')
    await userEvent.click(await screen.findByRole('radio', { name: /override/i }))
    await userEvent.click(screen.getByRole('button', { name: /save review/i }))
    expect(await screen.findByText('An override needs a reason.')).toBeInTheDocument()
    expect(screen.getByText('Choose the new status.')).toBeInTheDocument()
    expect(posted).toBe(0)
  })

  it('moves focus to the first invalid field on a failed submit', async () => {
    mockWorkspace()
    open('?req=NI.2')
    await userEvent.click(await screen.findByRole('radio', { name: /override/i }))
    await userEvent.click(screen.getByRole('button', { name: /save review/i }))
    await waitFor(() => expect(screen.getByRole('combobox', { name: /new status/i })).toHaveFocus())
    await userEvent.click(screen.getByRole('combobox', { name: /new status/i }))
    await userEvent.click(await screen.findByRole('option', { name: /supported/i }))
    await userEvent.click(screen.getByRole('button', { name: /save review/i }))
    await waitFor(() => expect(screen.getByLabelText(/^reason/i)).toHaveFocus())
  })

  it('sends one event key per action and reuses it when retrying', async () => {
    mockWorkspace()
    const bodies: Record<string, unknown>[] = []
    server.use(
      http.post('*/api/findings/:id/reviews', async ({ request }) => {
        bodies.push((await request.json()) as Record<string, unknown>)
        if (bodies.length === 1)
          return HttpResponse.json(
            { error: { code: 'internal_error', message: 'Boom' } },
            { status: 500 },
          )
        return HttpResponse.json(
          {
            id: 'a1',
            seq: 1,
            run_id: RUN_ID,
            finding_id: 'x',
            reviewer_ref: 'reviewer:demo',
            action: 'confirm',
            new_status: null,
            reason: null,
            event_key: bodies[1]!.event_key,
            created_at: '2026-12-22T20:00:00Z',
          },
          { status: 201 },
        )
      }),
    )
    open('?req=NI.2')
    const save = await screen.findByRole('button', { name: /save review/i })
    await userEvent.click(save)
    expect(await screen.findByText(/it will not be recorded twice/i)).toBeInTheDocument()
    await userEvent.click(save)
    await waitFor(() => expect(bodies).toHaveLength(2))
    expect(bodies[0]!.event_key).toBeTruthy()
    expect(bodies[1]!.event_key).toBe(bodies[0]!.event_key)
    expect(bodies[0]).toMatchObject({ action: 'confirm', reviewer_ref: 'reviewer:demo' })
  })

  it('blocks submit when "Reviewing as" is empty', async () => {
    mockWorkspace()
    let posted = 0
    server.use(
      http.post('*/api/findings/:id/reviews', () => {
        posted += 1
        return HttpResponse.json({}, { status: 201 })
      }),
    )
    open('?req=NI.2')
    const field = await screen.findByLabelText('Reviewing as')
    await userEvent.clear(field)
    await userEvent.click(screen.getByRole('button', { name: /save review/i }))
    expect(await screen.findByText('Required')).toBeInTheDocument()
    expect(posted).toBe(0)
  })

  it('shows the review history timeline and the effective status', async () => {
    const reviews = reviewState({
      review_status: 'in_progress',
      actions: [
        {
          id: 'a1',
          seq: 1,
          run_id: RUN_ID,
          finding_id: 'x',
          reviewer_ref: 'reviewer:ana',
          action: 'override',
          new_status: 'supported',
          reason: 'Notes refer to the left knee',
          event_key: 'k1',
          created_at: '2026-12-22T20:00:00Z',
        },
      ],
    })
    reviews.actions[0]!.finding_id = '66666666-6666-4666-8666-666666666662'
    const f = reviews.findings.find((x) => x.requirement_key === 'NI.2')!
    Object.assign(f, {
      effective_status: 'supported',
      review_marker: 'overridden',
      open_item: false,
      latest_action_seq: 1,
    })
    mockWorkspace({ reviews })
    open('?req=NI.2')
    const history = await screen.findByRole('list', { name: /review history/i })
    expect(within(history).getByText('Notes refer to the left knee')).toBeInTheDocument()
    expect(within(history).getByText('reviewer:ana')).toBeInTheDocument()
    expect(screen.getByText(/Machine finding:/)).toBeInTheDocument()
  })
})

describe('WorkspacePage finish and cancel', () => {
  it('lists open items in the finish dialog and resumes with finalize + idempotency key', async () => {
    mockWorkspace()
    const bodies: Record<string, unknown>[] = []
    server.use(
      http.post(`*/api/runs/${RUN_ID}/resume`, async ({ request }) => {
        bodies.push((await request.json()) as Record<string, unknown>)
        return HttpResponse.json(
          { run_id: RUN_ID, job_id: 'j', intent: 'finalize', cutoff_seq: 0, created: true },
          { status: 202 },
        )
      }),
    )
    open()
    await userEvent.click(await screen.findByRole('button', { name: /finish review/i }))
    const dialog = await screen.findByRole('dialog', { name: /finish review/i })
    const items = within(dialog).getByRole('list', { name: /open items/i })
    expect(within(items).getByText('NI.2')).toBeInTheDocument()
    expect(
      within(dialog).getByText(/does not imply that the payer will accept/i),
    ).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Finish review' }))
    await waitFor(() => expect(bodies).toHaveLength(1))
    expect(bodies[0]).toMatchObject({ intent: 'finalize', requested_by: 'reviewer:demo' })
    expect(String(bodies[0]!.idempotency_key)).toMatch(/^ui-finalize-/)
  })

  it('cancel run asks for confirmation first', async () => {
    mockWorkspace()
    let calls = 0
    server.use(
      http.post(`*/api/runs/${RUN_ID}/resume`, () => {
        calls += 1
        return HttpResponse.json(
          { run_id: RUN_ID, job_id: 'j', intent: 'cancel', cutoff_seq: 0, created: true },
          { status: 202 },
        )
      }),
    )
    open()
    await userEvent.click(await screen.findByRole('button', { name: /cancel run/i }))
    const dialog = await screen.findByRole('dialog', { name: /cancel this run/i })
    expect(calls).toBe(0)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Keep reviewing' }))
    expect(calls).toBe(0)
  })

  it('hides finish and cancel once the run is completed', async () => {
    mockWorkspace({
      run: {
        ...runDetail,
        status: 'completed',
        review_status: 'reviewed',
        completed_at: '2026-12-22T21:00:00Z',
      },
      reviews: reviewState({ run_status: 'completed', review_status: 'reviewed' }),
    })
    open('?req=NI.2')
    await screen.findByRole('heading', { level: 2, name: 'Laterality consistent with the order' })
    expect(screen.queryByRole('button', { name: /finish review/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /cancel run/i })).not.toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: /report/i }).length).toBeGreaterThan(0)
    expect(screen.getByText(/review is closed/i)).toBeInTheDocument()
  })
})

describe('WorkspacePage run states', () => {
  it('shows the stage, error code and detail for a failed run', async () => {
    mockWorkspace({
      run: {
        ...runDetail,
        status: 'failed',
        stage: 'extract_documents',
        error_code: 'NO_READABLE_DOCUMENTS',
        error_detail: 'All documents failed processing.',
        findings: [],
      },
    })
    open()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Run failed at "Read documents"')
    expect(alert).toHaveTextContent('NO_READABLE_DOCUMENTS')
    expect(alert).toHaveTextContent('All documents failed processing.')
    expect(await screen.findByText('This run produced no findings')).toBeInTheDocument()
  })

  it('shows a read-only notice for a cancelled run', async () => {
    mockWorkspace({ run: { ...runDetail, status: 'cancelled' } })
    open()
    expect(await screen.findByText('This run was cancelled')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /finish review/i })).not.toBeInTheDocument()
  })

  it('renders the pipeline stepper from stage events while running', async () => {
    mockWorkspace({
      run: {
        ...runDetail,
        status: 'running',
        stage: 'extract_facts',
        findings: [],
        stages: [
          {
            id: 1,
            stage: 'validate_case',
            event_type: 'stage_started',
            detail: {},
            created_at: '2026-12-22T19:01:55Z',
          },
          {
            id: 2,
            stage: 'validate_case',
            event_type: 'stage_completed',
            detail: {},
            created_at: '2026-12-22T19:01:56Z',
          },
          {
            id: 3,
            stage: 'extract_documents',
            event_type: 'stage_started',
            detail: {},
            created_at: '2026-12-22T19:01:56Z',
          },
        ],
      },
    })
    open()
    const stepper = await screen.findByRole('region', { name: /analysis pipeline/i })
    const steps = within(stepper).getAllByRole('listitem')
    expect(steps).toHaveLength(8)
    expect(steps[0]).toHaveTextContent('Validate case: completed')
    expect(steps[1]).toHaveTextContent('Read documents: in progress')
    expect(steps[1]).toHaveAttribute('aria-current', 'step')
    expect(steps[6]).toHaveTextContent('Await review: pending')
  })

  it('names unreadable documents and explains the needs-review rule (FR-19)', async () => {
    mockWorkspace({
      run: {
        ...runDetail,
        completeness: {
          documents_total: 3,
          documents_readable: 2,
          unreadable_documents: [
            {
              filename: '03_xray_report_scan.pdf',
              error_code: 'FILE_IMAGE_ONLY',
              document_id: 'd9',
            },
          ],
          document_warnings: [
            { kind: 'instruction_like_text', filename: '02_note.txt', document_id: 'd8' },
          ],
        },
      },
      caseData: { ...caseDetail, document_counts: { total: 3, processed: 2, failed: 1 } },
    })
    open()
    expect(await screen.findByText('1 document could not be read')).toBeInTheDocument()
    expect(screen.getByText('03_xray_report_scan.pdf')).toBeInTheDocument()
    expect(screen.getByText('FILE_IMAGE_ONLY')).toBeInTheDocument()
    expect(screen.getByText(/FR-19/)).toBeInTheDocument()
    expect(screen.getByText(/instruction-like text/)).toBeInTheDocument()
  })

  it('explains why Start analysis is unavailable', async () => {
    mockWorkspace({
      caseData: {
        ...caseDetail,
        policy_version: { ...caseDetail.policy_version, review_status: 'proposed' },
      },
    })
    open()
    const start = await screen.findByRole('button', { name: /start analysis/i })
    expect(start).toHaveAttribute('aria-disabled', 'true')
    expect(start).toHaveTextContent(/proposed, not confirmed/i)
  })

  it('offers an upload CTA when the case has no documents and no runs', async () => {
    server.use(
      http.get(`*/api/cases/${CASE_ID}`, () =>
        HttpResponse.json({
          ...caseDetail,
          document_counts: { total: 0, processed: 0, failed: 0 },
        }),
      ),
      http.get(`*/api/cases/${CASE_ID}/documents`, () => HttpResponse.json([])),
      http.get(`*/api/cases/${CASE_ID}/runs`, () => HttpResponse.json([])),
    )
    open()
    expect(await screen.findByText('No documents yet')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /add documents/i }).length).toBeGreaterThan(0)
  })

  it('shows the API error code when the case cannot be loaded', async () => {
    server.use(
      http.get(`*/api/cases/${CASE_ID}`, () =>
        HttpResponse.json(
          { error: { code: 'not_found', message: 'Case not found' } },
          { status: 404 },
        ),
      ),
    )
    open()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Case not found')
    expect(alert).toHaveTextContent('not_found')
  })
})
