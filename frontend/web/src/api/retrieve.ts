import { api } from './client'
import type { components } from './client'

/** A single hydrated search result (chunk + score + enrichments). */
export type SearchResultItem = components['schemas']['SearchResultItem']

/** Full response from `POST /retrieve/search`. */
export type SearchResultResponse = components['schemas']['SearchResultResponse']

/** Arguments for a context search — mirrors the relevant `SearchRequest` fields. */
export interface SearchContextArgs {
  query: string
  /** Logical collection to scope to; omit/empty for cross-collection search. */
  collection?: string
  /** Maximum number of context chunks to retrieve. */
  topK?: number
}

/**
 * Retrieve context for a chat turn via `POST /retrieve/search`.
 *
 * The backend runs the full route → pre_retrieve → retrieve → refine pipeline
 * server-side and returns ranked chunks already hydrated with `content`,
 * `chunk_id`, `source`, and `score` — exactly the context the client needs to
 * assemble a RAG prompt. openapi-fetch returns `{ data, error }` rather than
 * throwing, so we normalize a failure into a thrown Error for the caller.
 */
export async function searchContext({
  query,
  collection,
  topK,
}: SearchContextArgs): Promise<SearchResultResponse> {
  const { data, error } = await api.POST('/retrieve/search', {
    body: {
      query,
      // Send collection only when set; an empty string would over-narrow.
      collection: collection?.trim() ? collection.trim() : null,
      top_k: topK ?? null,
    },
  })
  if (data) return data
  throw asError(error, 'retrieve search failed')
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
