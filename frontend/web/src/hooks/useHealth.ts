import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import type { components } from '../api/client'

export type HealthResponse = components['schemas']['HealthResponse']
export type StoreHealth = components['schemas']['StoreHealthSchema']

/**
 * Polls GET /health (tri-store status) through the /api proxy.
 *
 * The backend returns 503 when any store is down; openapi-fetch surfaces that
 * as `error` rather than throwing, so we read `data` for the live store list.
 */
export function useHealth() {
  return useQuery<HealthResponse>({
    queryKey: ['health'],
    queryFn: async () => {
      const { data, error } = await api.GET('/health', {})
      // A 503 (some store unhealthy) still carries a typed body we want to show.
      if (data) return data
      throw error ?? new Error('health check failed')
    },
    refetchInterval: 15_000,
    staleTime: 10_000,
  })
}
