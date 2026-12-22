import { useQuery } from '@tanstack/react-query'
import { absoluteUrl } from '../client'
import { errorFromResponse, networkError } from '../errors'
import { keys } from '../keys'
import type { Health } from '../types'

/**
 * GET /health. The API answers 503 with the same body when the database is down, so a 503
 * returns the body (status "degraded") instead of throwing. An unreachable API makes the
 * query error (ApiError status 0), which the UI shows as "API offline".
 */
export function useHealth() {
  return useQuery({
    queryKey: keys.health,
    queryFn: async (): Promise<Health> => {
      let res: Response
      try {
        res = await fetch(absoluteUrl('/health'))
      } catch (cause) {
        throw networkError(cause)
      }
      if (res.ok || res.status === 503) return (await res.json()) as Health
      throw await errorFromResponse(res)
    },
    refetchInterval: 30_000,
    retry: 0,
    staleTime: 10_000,
  })
}
