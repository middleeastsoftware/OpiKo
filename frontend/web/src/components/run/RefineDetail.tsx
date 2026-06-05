import type { RefineStage } from '../../api/types'
import { Badge } from '../ui'
import { SubHead, KV, Row, EmptyNote, StageNote } from './detailPrimitives'
import { shortId } from './shortId'

/**
 * refine → steps chips, reranker chip, ranked survivors (`orig → rerank` with
 * an up-highlight when reranking lifted the score), and the DROPPED · AND WHY
 * panel (hatched bg) listing each dropped chunk_id + a reason chip.
 *
 * The live backend may run refine *without* reranking (Cohere unconfigured):
 * `rerank_score` comes back null and `rerank_provider` null. In that case the
 * delta collapses to the original score only, and `dropped` is often empty.
 */

/** Human labels for dropped-chunk reasons, ported from the prototype's REASON map. */
const REASON_LABEL: Record<string, string> = {
  dedup: 'duplicate',
  semantic_dedup: 'dup ≥0.95',
  hash_dedup: 'exact dup',
  min_length: 'too short',
  score: 'below θ',
  top_n: 'cut at top-n',
}

export function RefineDetail({ stage }: { stage: RefineStage }) {
  const steps = stage.steps_applied ?? []
  const ranked = stage.ranked ?? []
  const dropped = stage.dropped ?? []

  if (stage.status === 'failed') {
    return <StageNote>{`refine failed — ${stage.error ?? 'unknown error'}`}</StageNote>
  }

  return (
    <>
      <KV>
        <Row label="steps">
          <span className="inline-flex flex-wrap gap-x-2 gap-y-1">
            {steps.length > 0 ? (
              steps.map((s) => <Badge key={s}>{s}</Badge>)
            ) : (
              <span className="font-mono text-[12.5px] text-faint">—</span>
            )}
          </span>
        </Row>
        <Row label="reranker">
          {stage.rerank_provider ? (
            <Badge tone="signal">{stage.rerank_provider}</Badge>
          ) : (
            <span className="font-mono text-[12.5px] text-faint">none · score order</span>
          )}
        </Row>
      </KV>

      <SubHead>survived · ranked {ranked.length}</SubHead>
      {ranked.length === 0 ? (
        <EmptyNote>▢ no chunks survived refine</EmptyNote>
      ) : (
        <div className="flex flex-col gap-[7px] mt-3">
          {ranked.map((r) => {
            const reranked = r.rerank_score != null
            const lifted = reranked && r.rerank_score! > r.original_score
            return (
              <div
                key={r.chunk_id}
                className="flex items-center gap-3 px-3 py-[10px] border border-line rounded-[9px] bg-bg2"
              >
                <span className="font-mono text-[11px] text-signal w-[26px]">#{r.rank}</span>
                <span className="font-mono text-[11px] text-dim">{shortId(r.chunk_id)}</span>
                <span className="font-mono text-[12px] text-dim tabular-nums ml-auto">
                  <b className="text-ink">{r.original_score.toFixed(3)}</b>
                  {reranked && (
                    <>
                      {' '}
                      <span className="text-faint">→</span>{' '}
                      <b className={lifted ? 'text-signal' : 'text-ink'}>
                        {r.rerank_score!.toFixed(3)}
                      </b>
                    </>
                  )}
                </span>
              </div>
            )
          })}
        </div>
      )}

      <SubHead className="text-danger">dropped · {dropped.length} — and why</SubHead>
      <div className="mt-3 border border-dashed border-line2 rounded-[9px] px-[13px] py-3 bg-[repeating-linear-gradient(135deg,transparent,transparent_7px,rgba(242,95,90,0.025)_7px,rgba(242,95,90,0.025)_14px)]">
        {dropped.length === 0 ? (
          <div className="font-mono text-faint text-[12px] py-1 text-center">
            nothing dropped — every retrieved chunk survived refine
          </div>
        ) : (
          dropped.map((d) => (
            <div key={d.chunk_id} className="flex items-center gap-[11px] py-[6px] text-[12.5px] text-dim">
              <span className="text-danger font-mono">✕</span>
              <span className="font-mono text-[11px] text-faint">{shortId(d.chunk_id)}</span>
              <span className="text-[12px] text-dim">removed during refine</span>
              <span className="ml-auto font-mono text-[10px] tracking-[0.8px] uppercase text-amber bg-amber/10 border border-amber/25 px-2 py-[3px] rounded-[6px]">
                {REASON_LABEL[d.reason] ?? d.reason}
              </span>
            </div>
          ))
        )}
      </div>
    </>
  )
}
