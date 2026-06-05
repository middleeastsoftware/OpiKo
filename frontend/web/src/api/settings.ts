import { useQuery } from '@tanstack/react-query'
import { api } from './client'
import type { components } from './client'

export type SettingsResponse = components['schemas']['SettingsResponse']
export type SettingValueInfo = components['schemas']['SettingValueInfo']
export type ProviderStatusResponse = components['schemas']['ProviderStatusResponse']
export type ProviderStatus = components['schemas']['ProviderStatus']

/**
 * Read-only backend config (`GET /settings`) — every field resolved to its
 * value + source (database / environment / default), with secrets masked.
 */
export function useBackendSettings() {
  return useQuery<SettingsResponse>({
    queryKey: ['settings'],
    queryFn: async () => {
      const { data, error } = await api.GET('/settings', {})
      if (data) return data
      throw error ?? new Error('failed to load settings')
    },
    staleTime: 60_000,
  })
}

/**
 * Provider status overview (`GET /settings/providers`) — per-provider key
 * availability and which config fields reference each one.
 */
export function useProviderStatus() {
  return useQuery<ProviderStatusResponse>({
    queryKey: ['settings', 'providers'],
    queryFn: async () => {
      const { data, error } = await api.GET('/settings/providers', {})
      if (data) return data
      throw error ?? new Error('failed to load provider status')
    },
    staleTime: 60_000,
  })
}
