/**
 * Friendly aliases over the generated OpenAPI schema (`components["schemas"]`).
 *
 * Run-page components import clean names from here instead of indexing into the
 * generated `schema.d.ts` everywhere. Nothing here is hand-written — every type
 * is re-exported straight from the generated schema, so it stays in sync with
 * the backend on `npm run gen:api`.
 */
import type { components } from './client'

/** A full end-to-end pipeline run with its ordered stage traces. */
export type PipelineRun = components['schemas']['PipelineRun']

/** Request body for `POST /pipeline/run`. */
export type PipelineRunRequest = components['schemas']['PipelineRunRequest']

/** Overall outcome of a run: running | completed | failed | partial. */
export type RunStatus = components['schemas']['RunStatus']

/** Outcome of an individual stage: ok | skipped | failed. */
export type StageStatus = components['schemas']['StageStatus']

/* ---- per-stage traces (the discriminated union on `stage`) ---- */
export type RouteStage = components['schemas']['RouteStage']
export type PreRetrieveStage = components['schemas']['PreRetrieveStage']
export type RetrieveStage = components['schemas']['RetrieveStage']
export type RefineStage = components['schemas']['RefineStage']

/** One element of `PipelineRun.stages` — discriminated by `.stage`. */
export type PipelineStage = NonNullable<PipelineRun['stages']>[number]

/* ---- leaf rows inside stage traces ---- */
export type RetrieveHit = components['schemas']['RetrieveHit']
export type RankedChunkTrace = components['schemas']['RankedChunkTrace']
export type DroppedChunk = components['schemas']['DroppedChunk']
