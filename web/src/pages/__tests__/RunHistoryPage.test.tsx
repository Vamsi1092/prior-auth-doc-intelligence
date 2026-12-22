import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { RunHistoryPage } from '@/pages/runs'
import { server } from '@/test/server'
import { renderRoutes } from '@/test/render'
import { CASE_ID, RUN1, RUN2, runDetails, runItems } from '@/test/runsFixtures'
import { caseItems } from '@/test/fixtures'

const routes = [{ path: '/cases/:caseId/runs', element: <RunHistoryPage /> }]

function mock() {
  server.use(
    http.get('*/api/cases/:id', () =>
      HttpResponse.json({
        ...caseItems[0],
        policy_version: {},
        document_counts: caseItems[0]!.document_counts,
      }),
    ),
    http.get('*/api/cases/:id/runs', () => HttpResponse.json(runItems)),
    http.get('*/api/runs/:id', ({ params }) => HttpResponse.json(runDetails[params.id as string])),
  )
}

describe('RunHistoryPage', () => {
  it('renders one card per run with status, review chips and actions', async () => {
    mock()
    renderRoutes(routes, [`/cases/${CASE_ID}/runs`])
    const cards = await screen.findAllByTestId('run-card')
    expect(cards).toHaveLength(2)
    expect(within(cards[0]!).getByText('Run #2')).toBeInTheDocument()
    expect(within(cards[0]!).getByText('Awaiting review')).toBeInTheDocument()
    expect(within(cards[1]!).getByText('Run #1')).toBeInTheDocument()
    expect(within(cards[1]!).getByText('Failed')).toBeInTheDocument()
    expect(within(cards[0]!).getByRole('link', { name: /open in workspace/i })).toHaveAttribute(
      'href',
      `/cases/${CASE_ID}?run=${RUN2}`,
    )
    expect(within(cards[1]!).getByRole('link', { name: /open report/i })).toHaveAttribute(
      'href',
      `/runs/${RUN1}/report`,
    )
  })

  it('shows what changed in the input manifest versus the previous run', async () => {
    mock()
    renderRoutes(routes, [`/cases/${CASE_ID}/runs`])
    const cards = await screen.findAllByTestId('run-card')
    const second = cards[0]!
    expect(await within(second).findByText('03_new_note.txt')).toBeInTheDocument()
    const diff = within(second).getByTestId('manifest-diff')
    expect(diff).toHaveTextContent('1 added')
    expect(diff).toHaveTextContent('1 removed')
    expect(diff).toHaveTextContent('1 unchanged')
    expect(within(second).getByText('Added')).toBeInTheDocument()
    expect(within(second).getByText('02_old_note.txt')).toBeInTheDocument()
    expect(within(second).getByText('Removed')).toBeInTheDocument()
    expect(within(cards[1]!).getByText('First run: initial inputs.')).toBeInTheDocument()
  })

  it('shows the stage timeline, retries, error detail and usage', async () => {
    mock()
    renderRoutes(routes, [`/cases/${CASE_ID}/runs`])
    const failed = (await screen.findAllByTestId('run-card'))[1]!
    expect(await within(failed).findByText('2 retries')).toBeInTheDocument()
    expect(within(failed).getByText('Provider returned 503 after retries')).toBeInTheDocument()
    expect(within(failed).getByText('PROVIDER_UNAVAILABLE')).toBeInTheDocument()
    expect(within(failed).getByText('LLM calls')).toBeInTheDocument()
    expect(within(failed).getByText('1,200')).toBeInTheDocument()
  })

  it('collapses and expands a run', async () => {
    mock()
    renderRoutes(routes, [`/cases/${CASE_ID}/runs`])
    const card = (await screen.findAllByTestId('run-card'))[0]!
    const btn = within(card).getByRole('button', { name: /collapse run 2/i })
    await userEvent.click(btn)
    expect(within(card).queryByText('Input manifest')).not.toBeInTheDocument()
    expect(within(card).getByRole('button', { name: /expand run 2/i })).toHaveAttribute(
      'aria-expanded',
      'false',
    )
  })

  it('shows an empty state when the case has no runs', async () => {
    mock()
    server.use(http.get('*/api/cases/:id/runs', () => HttpResponse.json([])))
    renderRoutes(routes, [`/cases/${CASE_ID}/runs`])
    expect(await screen.findByText('No runs yet')).toBeInTheDocument()
  })
})
