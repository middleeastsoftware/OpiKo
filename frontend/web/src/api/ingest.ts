import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './client'
import type { components } from './client'

/* ----------------------------------------------------------------- types -- */

/** Compact document row for the list table (`GET /ingest/documents`). */
export type DocumentSummary = components['schemas']['DocumentSummary']
/** A document plus all its chunks (`GET /ingest/documents/{doc_id}`). */
export type DocumentDetail = components['schemas']['DocumentDetail']
/** One chunk within a document detail. */
export type ChunkSummary = components['schemas']['ChunkSummary']
/** Compact ingest-job row (`GET /ingest/jobs`). */
export type JobSummary = components['schemas']['JobSummary']
/** A job plus its recorded errors (`GET /ingest/jobs/{job_id}`). */
export type JobDetail = components['schemas']['JobDetail']
/** A single per-document ingest error. */
export type IngestErrorSchema = components['schemas']['IngestErrorSchema']
/** `{ count }` envelope returned by embed/enrich runners. */
export type CountResponse = components['schemas']['CountResponse']
/** Result of retrying a job's failed documents. */
export type RetryResponse = components['schemas']['RetryResponse']
/** Document lifecycle status values, for the status filter select. */
export type DocumentStatus = components['schemas']['DocumentStatus']

/** Status values a document can hold — drives the status filter dropdown. */
export const DOCUMENT_STATUSES: DocumentStatus[] = [
  'pending',
  'loading',
  'chunking',
  'enriching',
  'embedding',
  'storing',
  'completed',
  'failed',
]

/* ------------------------------------------------------------- documents -- */

interface DocumentsParams {
  /** Filter by logical collection (omit/empty for all collections). */
  collection?: string
  /** Filter by lifecycle status (omit for all statuses). */
  status?: string
  limit?: number
  offset?: number
}

/**
 * List documents (`GET /ingest/documents`), paginated and optionally filtered
 * by collection and status. `keepPreviousData` keeps the prior page visible
 * while the next page loads so pagination doesn't flash empty.
 */
export function useDocuments({
  collection,
  status,
  limit = 25,
  offset = 0,
}: DocumentsParams = {}) {
  return useQuery<DocumentSummary[]>({
    queryKey: ['ingest', 'documents', { collection, status, limit, offset }],
    queryFn: async () => {
      const { data, error } = await api.GET('/ingest/documents', {
        params: {
          query: {
            limit,
            offset,
            // Send filters only when set; an empty string would over-narrow.
            collection: collection?.trim() ? collection.trim() : undefined,
            status: status?.trim() ? status.trim() : undefined,
          },
        },
      })
      if (data) return data
      throw asError(error, 'failed to list documents')
    },
    placeholderData: (prev) => prev,
  })
}

/**
 * Fetch a single document with all its chunks (`GET /ingest/documents/{id}`).
 * Enabled only when an id is selected, driving the detail drawer.
 */
export function useDocument(docId: string | undefined) {
  return useQuery<DocumentDetail>({
    queryKey: ['ingest', 'document', docId],
    enabled: Boolean(docId),
    queryFn: async () => {
      const { data, error } = await api.GET('/ingest/documents/{doc_id}', {
        params: { path: { doc_id: docId! } },
      })
      if (data) return data
      throw asError(error, 'document not found')
    },
  })
}

/* ------------------------------------------------------------------ jobs -- */

interface JobsParams {
  limit?: number
  offset?: number
}

/** List ingest jobs (`GET /ingest/jobs`), most recent first, paginated. */
export function useJobs({ limit = 25, offset = 0 }: JobsParams = {}) {
  return useQuery<JobSummary[]>({
    queryKey: ['ingest', 'jobs', { limit, offset }],
    queryFn: async () => {
      const { data, error } = await api.GET('/ingest/jobs', {
        params: { query: { limit, offset } },
      })
      if (data) return data
      throw asError(error, 'failed to list jobs')
    },
    placeholderData: (prev) => prev,
  })
}

/** Fetch a single job with its error records (`GET /ingest/jobs/{id}`). */
export function useJob(jobId: string | undefined) {
  return useQuery<JobDetail>({
    queryKey: ['ingest', 'job', jobId],
    enabled: Boolean(jobId),
    queryFn: async () => {
      const { data, error } = await api.GET('/ingest/jobs/{job_id}', {
        params: { path: { job_id: jobId! } },
      })
      if (data) return data
      throw asError(error, 'job not found')
    },
  })
}

/* --------------------------------------------------------------- actions -- */

/**
 * Retry all failed documents in a job (`POST /ingest/jobs/{id}/retry`).
 * On success, invalidate the jobs list + this job's detail so the new
 * succeeded/failed counts reflect the re-ingest.
 */
export function useRetryJob() {
  const qc = useQueryClient()
  return useMutation<RetryResponse, Error, string>({
    mutationKey: ['ingest', 'retry'],
    mutationFn: async (jobId) => {
      const { data, error } = await api.POST('/ingest/jobs/{job_id}/retry', {
        params: { path: { job_id: jobId } },
      })
      if (data) return data
      throw asError(error, 'retry failed')
    },
    onSuccess: (_data, jobId) => {
      void qc.invalidateQueries({ queryKey: ['ingest', 'jobs'] })
      void qc.invalidateQueries({ queryKey: ['ingest', 'job', jobId] })
      void qc.invalidateQueries({ queryKey: ['ingest', 'documents'] })
    },
  })
}

/**
 * Run all pending embeddings globally (`POST /ingest/embed`). Returns the
 * number of chunks embedded. Invalidates document lists so chunk embedding
 * statuses refresh.
 */
export function useRunEmbed() {
  const qc = useQueryClient()
  return useMutation<CountResponse, Error, void>({
    mutationKey: ['ingest', 'embed'],
    mutationFn: async () => {
      const { data, error } = await api.POST('/ingest/embed', {})
      if (data) return data
      throw asError(error, 'embed run failed')
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['ingest', 'documents'] })
      void qc.invalidateQueries({ queryKey: ['ingest', 'document'] })
    },
  })
}

/**
 * Run pending enrichments globally (`POST /ingest/enrich`). Omitting `type`
 * runs all configured enrichers; `force=false` skips already-enriched chunks.
 * Returns the number of chunks enriched.
 */
export function useRunEnrich() {
  const qc = useQueryClient()
  return useMutation<CountResponse, Error, void>({
    mutationKey: ['ingest', 'enrich'],
    mutationFn: async () => {
      const { data, error } = await api.POST('/ingest/enrich', {
        body: { force: false },
      })
      if (data) return data
      throw asError(error, 'enrich run failed')
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['ingest', 'documents'] })
      void qc.invalidateQueries({ queryKey: ['ingest', 'document'] })
    },
  })
}

/* --------------------------------------------------------------- helpers -- */

/** Coerce openapi-fetch's `error` (typed body, string, or unknown) into Error. */
function asError(error: unknown, fallback: string): Error {
  if (error instanceof Error) return error
  const detail = extractDetail(error)
  return new Error(detail ?? fallback)
}

function extractDetail(error: unknown): string | null {
  if (typeof error === 'string') return error
  if (error && typeof error === 'object') {
    if ('message' in error && typeof (error as { message: unknown }).message === 'string') {
      return (error as { message: string }).message
    }
    if ('detail' in error) {
      const detail = (error as { detail: unknown }).detail
      if (typeof detail === 'string') return detail
      if (Array.isArray(detail) && detail.length > 0) {
        const first = detail[0] as { msg?: unknown }
        if (typeof first?.msg === 'string') return first.msg
      }
    }
  }
  return null
}
