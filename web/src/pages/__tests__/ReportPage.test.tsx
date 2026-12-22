import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { ReportPage } from '@/pages/report'
import { server } from '@/test/server'
import { renderRoutes } from '@/test/render'
import { reportJson, RUN1, runDetails, snap } from '@/test/runsFixtures'

const routes = [{ path: '/runs/:runId/report', element: <ReportPage /> }]
const HTML = '<html><head><title>t</title></head><body><h1>Documentation report</h1></body></html>'

function mock(snapshots = [snap('original', 'html', 0, 'a'.repeat(64))]) {
  const calls: URLSearchParams[] = []
  server.use(
    http.get('*/api/runs/:id', () => HttpResponse.json(runDetails[RUN1])),
    http.get('*/api/runs/:id/reports', () => HttpResponse.json(snapshots)),
    http.get('*/api/runs/:id/report', ({ request }) => {
      const q = new URL(request.url).searchParams
      calls.push(q)
      const headers = { 'X-Content-SHA256': 'b'.repeat(64) }
      return q.get('format') === 'html'
        ? new HttpResponse(HTML, { headers: { ...headers, 'Content-Type': 'text/html' } })
        : HttpResponse.json(reportJson, { headers })
    }),
  )
  return calls
}

const finalized = [
  snap('original', 'html', 0, 'a'.repeat(64)),
  snap('reviewed', 'html', 3, 'b'.repeat(64)),
  snap('reviewed', 'json', 3, 'c'.repeat(64)),
]

describe('ReportPage', () => {
  it('shows a draft banner when no reviewed snapshot exists', async () => {
    const calls = mock()
    renderRoutes(routes, [`/runs/${RUN1}/report`])
    expect(await screen.findByTestId('report-banner-draft')).toHaveTextContent(
      'Draft: not yet finalized',
    )
    // The live draft is requested without kind/cutoff.
    await waitFor(() => expect(calls.length).toBeGreaterThan(0))
    expect(calls.every((q) => !q.has('kind') && !q.has('cutoff'))).toBe(true)
  })

  it('renders the HTML report in a fully sandboxed iframe', async () => {
    mock(finalized)
    renderRoutes(routes, [`/runs/${RUN1}/report`])
    const frame = await screen.findByTitle(/Report SYN-0001/)
    expect(frame.tagName).toBe('IFRAME')
    expect(frame).toHaveAttribute('sandbox', '')
    expect(frame.getAttribute('srcdoc')).toContain('<h1>Documentation report</h1>')
    expect(screen.getByTestId('report-banner-final')).toBeInTheDocument()
  })

  it('selects a snapshot and requests it by kind and cutoff', async () => {
    const calls = mock(finalized)
    renderRoutes(routes, [`/runs/${RUN1}/report`])
    await screen.findByTitle(/Report SYN-0001/)
    expect(calls.some((q) => q.get('kind') === 'reviewed' && q.get('cutoff') === '3')).toBe(true)

    await userEvent.click(screen.getByRole('combobox', { name: /snapshot/i }))
    await userEvent.click(await screen.findByRole('option', { name: /Original/ }))
    expect(await screen.findByTestId('report-banner-original')).toBeInTheDocument()
    await waitFor(() =>
      expect(calls.some((q) => q.get('kind') === 'original' && q.get('cutoff') === '0')).toBe(true),
    )
  })

  it('offers JSON and HTML downloads for the selected snapshot and shows hashes', async () => {
    mock(finalized)
    renderRoutes(routes, [`/runs/${RUN1}/report`])
    const json = await screen.findByRole('link', { name: /download json/i })
    expect(json).toHaveAttribute(
      'href',
      `/api/runs/${RUN1}/report?format=json&cutoff=3&kind=reviewed`,
    )
    expect(screen.getByRole('link', { name: /download html/i })).toHaveAttribute(
      'href',
      `/api/runs/${RUN1}/report?format=html&cutoff=3&kind=reviewed`,
    )
    expect(screen.getByRole('button', { name: /print/i })).toBeInTheDocument()
    expect(await screen.findByText('DHP-RAD-014 v2')).toBeInTheDocument()
    expect(screen.getByText('seq 3')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /copy html hash/i })).toBeInTheDocument()
  })

  it('shows the JSON view', async () => {
    mock(finalized)
    renderRoutes(routes, [`/runs/${RUN1}/report?format=json`])
    const pre = await screen.findByLabelText('Report JSON')
    expect(pre).toHaveTextContent('"report_kind": "reviewed"')
  })

  it('shows an API error with retry when snapshots cannot be loaded', async () => {
    mock()
    server.use(
      http.get('*/api/runs/:id/reports', () =>
        HttpResponse.json(
          { error: { code: 'not_found', message: 'Run not found.' } },
          { status: 404 },
        ),
      ),
    )
    renderRoutes(routes, [`/runs/${RUN1}/report`])
    expect(await screen.findByText('Run not found.')).toBeInTheDocument()
  })
})
