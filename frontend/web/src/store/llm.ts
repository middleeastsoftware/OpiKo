import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { LLMConfig } from '../llm/types'

const STORAGE_KEY = 'opiko-llm'

/**
 * Client-side generation settings, persisted to localStorage.
 *
 * SECURITY: the API key lives ONLY in this browser. It is never POSTed to the
 * OpiKo backend — generation runs client-side against the provider directly.
 */
interface LLMState extends LLMConfig {
  setProvider: (provider: LLMConfig['provider']) => void
  setModel: (model: string) => void
  setApiKey: (apiKey: string) => void
  setBaseUrl: (baseUrl: string) => void
}

export const useLLMStore = create<LLMState>()(
  persist(
    (set) => ({
      provider: 'openai',
      model: 'gpt-4o-mini',
      apiKey: '',
      baseUrl: '',
      setProvider: (provider) => set({ provider }),
      setModel: (model) => set({ model }),
      setApiKey: (apiKey) => set({ apiKey }),
      setBaseUrl: (baseUrl) => set({ baseUrl }),
    }),
    {
      name: STORAGE_KEY,
      // Persist only the config fields, never the action functions.
      partialize: ({ provider, model, apiKey, baseUrl }) => ({
        provider,
        model,
        apiKey,
        baseUrl,
      }),
    },
  ),
)

/** Read the current config as a plain `LLMConfig` (e.g. for `complete()`). */
export function selectLLMConfig(state: LLMState): LLMConfig {
  return {
    provider: state.provider,
    model: state.model,
    apiKey: state.apiKey,
    baseUrl: state.baseUrl,
  }
}
