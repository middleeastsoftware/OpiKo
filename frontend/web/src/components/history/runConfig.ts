import type { PipelineRun, PipelineStage } from '../../api/types'

/**
 * `PipelineRun.config` is an open `{ [k]: unknown }` map on the wire (the
 * request params echoed back). These readers pull the four config fields the
 * compare view diffs, coercing safely so a missing/odd value renders as `—`
 * rather than crashing render.
 */
export interface RunConfig {
  top_k: number | null
  score_threshold: number | null
  rerank_enabled: boolean | null
  collection: string | null
}

export function readConfig(run: PipelineRun | undefined): RunConfig {
  const c = (run?.config ?? {}) as Record<string, unknown>
  return {
    top_k: asNumber(c.top_k),
    score_threshold: asNumber(c.score_threshold),
    rerank_enabled: asBool(c.rerank_enabled),
    collection: asString(c.collection) ?? run?.collection ?? null,
  }
}

/** Compact per-stage facts used by the side-by-side compare rows. */
export interface StageFacts {
  status: string
  latency_ms: number
  summary: string
  /** retrieve: hit count + best score. */
  hits: number | null
  topScore: number | null
  shortCircuited: boolean | null
  /** refine: survivors + dropped + reranker. */
  ranked: number | null
  dropped: number | null
  rerankProvider: string | null
}

/** Project a single stage into the flat facts the compare grid compares. */
export function stageFacts(stage: PipelineStage | undefined): StageFacts | null {
  if (!stage) return null
  const facts: StageFacts = {
    status: stage.status,
    latency_ms: stage.latency_ms,
    summary: stage.summary,
    hits: null,
    topScore: null,
    shortCircuited: null,
    ranked: null,
    dropped: null,
    rerankProvider: null,
  }
  if (stage.stage === 'retrieve') {
    const hits = stage.hits ?? []
    facts.hits = hits.length
    facts.topScore = hits.length ? Math.max(...hits.map((h) => h.score)) : null
    facts.shortCircuited = stage.short_circuited
  }
  if (stage.stage === 'refine') {
    facts.ranked = (stage.ranked ?? []).length
    facts.dropped = (stage.dropped ?? []).length
    facts.rerankProvider = stage.rerank_provider ?? null
  }
  return facts
}

/** The ordered stage types a run can contain — the compare view walks these. */
export const STAGE_ORDER = ['route', 'pre_retrieve', 'retrieve', 'refine'] as const
export type StageType = (typeof STAGE_ORDER)[number]

/** Find a run's stage of a given type, or undefined when it never ran. */
export function findStage(
  run: PipelineRun | undefined,
  type: StageType,
): PipelineStage | undefined {
  return run?.stages?.find((s) => s.stage === type)
}

function asNumber(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}
function asBool(v: unknown): boolean | null {
  return typeof v === 'boolean' ? v : null
}
function asString(v: unknown): string | null {
  return typeof v === 'string' ? v : null
}
