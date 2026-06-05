import { useMutation } from '@tanstack/react-query'
import { api } from './client'
import type { components } from './client'

/** Request body for `POST /evaluate/run`. */
export type EvalRequest = components['schemas']['EvalRequest']

/** A single context chunk fed to the judge. */
export type EvalChunk = components['schemas']['EvalChunk']

/** Full evaluation result: RAGAS metrics + citation accuracy + overall. */
export type EvalResult = components['schemas']['EvalResult']

/** One named metric within an `EvalResult`. */
export type MetricScore = components['schemas']['MetricScore']

/**
 * Run a single evaluation over an assistant answer via `POST /evaluate/run`.
 *
 * The judge runs server-side against the backend's own key — the client only
 * sends the query, the generated answer, and the retrieved context chunks. No
 * client LLM key is involved. openapi-fetch returns `{ data, error }`, so we
 * normalize a failure into a thrown Error for TanStack Query's error channel.
 */
export function useEvaluate() {
  return useMutation<EvalResult, Error, EvalRequest>({
    mutationKey: ['evaluate', 'run'],
    mutationFn: async (body) => {
      const { data, error } = await api.POST('/evaluate/run', { body })
      if (data) return data
      throw asError(error, 'evaluation failed')
    },
  })
}

/** Coerce openapi-fetch's `error` body into an Error with a useful message. */
function asError(error: unknown, fallback: string): Error {
  if (error instanceof Error) return error
  if (typeof error === 'string') return new Error(error)
  if (error && typeof error === 'object' && 'detail' in error) {
    const detail = (error as { detail: unknown }).detail
    if (typeof detail === 'string') return new Error(detail)
    if (Array.isArray(detail) && detail.length > 0) {
      const first = detail[0] as { msg?: unknown }
      if (typeof first?.msg === 'string') return new Error(first.msg)
    }
  }
  return new Error(fallback)
}
