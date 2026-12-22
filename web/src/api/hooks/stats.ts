import { useQuery } from '@tanstack/react-query'
import { api, call } from '../client'
import { keys } from '../keys'

/** GET /stats -> exact dashboard counts (zero-filled per status). */
export function useStats() {
  return useQuery({
    queryKey: keys.stats,
    queryFn: () => call(api.GET('/stats')),
    refetchInterval: 15_000,
  })
}
