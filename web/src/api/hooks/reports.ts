import { useQuery } from '@tanstack/react-query'
import { api, apiUrl, buildPath, call, rawFetch } from '../client'
import { keys } from '../keys'
import type { ReportKind } from '../types'

/** GET /runs/{id}/reports -> stored immutable snapshots (kind, format, cutoff, hash). */
export function useReportSnapshots(runId: string | undefined) {
  return useQuery({
    queryKey: keys.runs.reports(runId ?? ''),
    enabled: !!runId,
    queryFn: () =>
      call(api.GET('/runs/{run_id}/reports', { params: { path: { run_id: runId! } } })),
  })
}

export interface ReportParams {
  cutoff?: number
  kind?: ReportKind
}

/** GET /runs/{id}/report?format=json -> the structured report (shape is not typed by the API). */
export function useReportJson(runId: string | undefined, p: ReportParams = {}) {
  return useQuery({
    queryKey: keys.runs.report(runId ?? '', { format: 'json', ...p }),
    enabled: !!runId,
    queryFn: async () => {
      const res = await rawFetch(
        buildPath(`/runs/${runId}/report`, { format: 'json', cutoff: p.cutoff, kind: p.kind }),
      )
      return {
        report: (await res.json()) as Record<string, unknown>,
        sha256: res.headers.get('X-Content-SHA256'),
        snapshotId: res.headers.get('X-Report-Snapshot'),
      }
    },
  })
}

/** GET /runs/{id}/report?format=html -> self-contained HTML. Render in a sandboxed iframe. */
export function useReportHtml(runId: string | undefined, p: ReportParams = {}) {
  return useQuery({
    queryKey: keys.runs.report(runId ?? '', { format: 'html', ...p }),
    enabled: !!runId,
    queryFn: async () => {
      const res = await rawFetch(
        buildPath(`/runs/${runId}/report`, { format: 'html', cutoff: p.cutoff, kind: p.kind }),
      )
      return {
        html: await res.text(),
        sha256: res.headers.get('X-Content-SHA256'),
        snapshotId: res.headers.get('X-Report-Snapshot'),
      }
    },
  })
}

/** Same-origin download URL for `<a href download>`. */
export function reportDownloadUrl(runId: string, format: 'json' | 'html', p: ReportParams = {}) {
  return apiUrl(`/runs/${runId}/report`, { format, cutoff: p.cutoff, kind: p.kind })
}
