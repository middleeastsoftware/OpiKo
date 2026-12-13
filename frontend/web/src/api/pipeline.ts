import { useMutation, useQuery } from '@tanstack/react-query'
import { api } from './client'
import type { PipelineRun, PipelineRunRequest } from './types'

/**
 * Run the full retrieval pipeline (route → pre_retrieve → retrieve → refine).
 *
 * Wraps `POST /pipeline/run`. openapi-fetch returns `{ data, error }` rather
 * than throwing, so we normalize an HTTP/validation failure into a thrown
 * Error for TanStack Query's `isError` / `error` channel.
 */
export function useRunPipeline() {
  return useMutation<PipelineRun, Error, PipelineRunRequest>({
    mutationKey: ['pipeline', 'run'],
    mutationFn: async (body) => {
      const { data, error } = await api.POST('/pipeline/run', { body })
      if (data) return data
      throw asError(error, 'pipeline run failed')
    },
  })
}

/**
 * Fetch a single run by id, with its per-stage traces hydrated from Mongo.
 * Wraps `GET /pipeline/runs/{run_id}`. Used by the (future) History detail view.
 */
export function useRun(runId: string | undefined) {
  return useQuery<PipelineRun>({
    queryKey: ['pipeline', 'run', runId],
    enabled: Boolean(runId),
    queryFn: async () => {
      const { data, error } = await api.GET('/pipeline/runs/{run_id}', {
        params: { path: { run_id: runId! } },
      })
      if (data) return data
      throw asError(error, 'run not found')
    },
  })
}

interface RunsParams {
  limit?: number
  offset?: number
}

/**
 * List recent run headers (stages omitted). Wraps `GET /pipeline/runs`.
 * Used by the (future) History list view.
 */
export function useRuns({ limit = 25, offset = 0 }: RunsParams = {}) {
  return useQuery<PipelineRun[]>({
    queryKey: ['pipeline', 'runs', limit, offset],
    queryFn: async () => {
      const { data, error } = await api.GET('/pipeline/runs', {
        params: { query: { limit, offset } },
      })
      if (data) return data
      throw asError(error, 'failed to list runs')
    },
  })
}

/** Coerce openapi-fetch's `error` (a typed body, string, or unknown) into an Error. */
function asError(error: unknown, fallback: string): Error {
  if (error instanceof Error) return error
  const detail = extractDetail(error)
  return new Error(detail ?? fallback)
}

function extractDetail(error: unknown): string | null {
  if (typeof error === 'string') return error
  if (error && typeof error === 'object' && 'detail' in error) {
    const detail = (error as { detail: unknown }).detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail) && detail.length > 0) {
      const first = detail[0] as { msg?: unknown }
      if (typeof first?.msg === 'string') return first.msg
    }
  }
  return null
}
