import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, call, rawFetch } from '../client'
import { keys } from '../keys'
import type { CaseCreate, UploadResponse } from '../types'

/** GET /cases (paginated; limit 1..100). Items include document_counts and latest_run. */
export function useCases(params: { limit?: number; offset?: number } = {}) {
  const p = { limit: params.limit ?? 100, offset: params.offset ?? 0 }
  return useQuery({
    queryKey: keys.cases.list(p),
    queryFn: () => call(api.GET('/cases', { params: { query: p } })),
    placeholderData: keepPreviousData,
  })
}

/** GET /cases/{id} -> CaseDetail (adds policy_version + document_counts). */
export function useCase(caseId: string | undefined) {
  return useQuery({
    queryKey: keys.cases.detail(caseId ?? ''),
    enabled: !!caseId,
    queryFn: () => call(api.GET('/cases/{case_id}', { params: { path: { case_id: caseId! } } })),
  })
}

/** GET /cases/{id}/documents */
export function useCaseDocuments(caseId: string | undefined) {
  return useQuery({
    queryKey: keys.cases.documents(caseId ?? ''),
    enabled: !!caseId,
    queryFn: () =>
      call(api.GET('/cases/{case_id}/documents', { params: { path: { case_id: caseId! } } })),
  })
}

/** POST /cases */
export function useCreateCase() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: CaseCreate) => call(api.POST('/cases', { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.cases.all }),
  })
}

/** POST /cases/{id}/documents (multipart, field name `files`). Returns per-file outcomes. */
export function useUploadDocuments(caseId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (files: File[]): Promise<UploadResponse> => {
      const form = new FormData()
      for (const f of files) form.append('files', f, f.name)
      const res = await rawFetch(`/cases/${caseId}/documents`, { method: 'POST', body: form })
      return (await res.json()) as UploadResponse
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.cases.documents(caseId) })
      void qc.invalidateQueries({ queryKey: keys.cases.detail(caseId) })
      void qc.invalidateQueries({ queryKey: keys.cases.all })
    },
  })
}

/** GET /documents/{id}/segments -> document + ordered segments (the evidence text). */
export function useDocumentSegments(documentId: string | undefined) {
  return useQuery({
    queryKey: keys.documents.segments(documentId ?? ''),
    enabled: !!documentId,
    // Segments are immutable once written.
    staleTime: Infinity,
    queryFn: () =>
      call(
        api.GET('/documents/{document_id}/segments', {
          params: { path: { document_id: documentId! } },
        }),
      ),
  })
}
