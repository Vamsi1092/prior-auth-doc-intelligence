import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, call } from '../client'
import { keys } from '../keys'

/** GET /policy-versions */
export function usePolicyVersions() {
  return useQuery({
    queryKey: keys.policies.list(),
    queryFn: () => call(api.GET('/policy-versions')),
    staleTime: 60_000,
  })
}

/** GET /policy-versions/{id} -> detail with the requirement tree. */
export function usePolicyVersion(versionId: string | undefined) {
  return useQuery({
    queryKey: keys.policies.detail(versionId ?? ''),
    enabled: !!versionId,
    queryFn: () =>
      call(
        api.GET('/policy-versions/{version_id}', { params: { path: { version_id: versionId! } } }),
      ),
  })
}

/** POST /policy-versions/{id}/review (decision: confirm | reject). */
export function useReviewPolicyVersion(versionId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { decision: 'confirm' | 'reject'; reviewer_ref: string }) =>
      call(
        api.POST('/policy-versions/{version_id}/review', {
          params: { path: { version_id: versionId } },
          body,
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.policies.all }),
  })
}
