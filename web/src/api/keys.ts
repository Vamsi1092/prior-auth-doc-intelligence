/**
 * Query-key factory. One source of truth so mutations invalidate precisely.
 * Convention: [resource, ...scope, params]. Invalidate a whole resource with keys.cases.all.
 */
export const keys = {
  health: ['health'] as const,
  stats: ['stats'] as const,
  policies: {
    all: ['policies'] as const,
    list: () => ['policies', 'list'] as const,
    detail: (versionId: string) => ['policies', 'detail', versionId] as const,
  },
  cases: {
    all: ['cases'] as const,
    list: (p: { limit: number; offset: number }) => ['cases', 'list', p] as const,
    detail: (caseId: string) => ['cases', 'detail', caseId] as const,
    documents: (caseId: string) => ['cases', 'documents', caseId] as const,
    runs: (caseId: string) => ['cases', 'runs', caseId] as const,
  },
  documents: {
    segments: (documentId: string) => ['documents', 'segments', documentId] as const,
  },
  runs: {
    all: ['runs'] as const,
    list: (p: object) => ['runs', 'list', p] as const,
    detail: (runId: string) => ['runs', 'detail', runId] as const,
    reviews: (runId: string) => ['runs', 'reviews', runId] as const,
    reports: (runId: string) => ['runs', 'reports', runId] as const,
    report: (runId: string, p: { format: string; cutoff?: number; kind?: string }) =>
      ['runs', 'report', runId, p] as const,
  },
}
