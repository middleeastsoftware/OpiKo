import createClient from 'openapi-fetch'
import type { paths } from './schema'

/**
 * Typed OpenAPI client for the OpiKo backend.
 *
 * baseUrl is '/api' so the SPA never talks to the backend origin directly —
 * the Vite dev server proxies '/api/*' → http://localhost:4321/* (CORS-free).
 */
export const api = createClient<paths>({ baseUrl: '/api' })

export type { paths, components } from './schema'
