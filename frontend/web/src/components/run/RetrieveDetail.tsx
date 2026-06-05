import type { RetrieveStage } from '../../api/types'
import { ScoreMeter } from './ScoreMeter'
import { KV, Row, MonoValue, SubHead, EmptyNote, StageNote } from './detailPrimitives'
import { shortId } from './shortId'

/**
 * retrieve → embed model / filters / params, then the hits table
 * (score + meter, chunk id, source, preview).
 *
 * Real responses can carry `filters: null` and an empty `hits` array; both
 * render cleanly. Scores fill the meter against a 0.6 scale to match the
 * prototype's `meter(score, .6)`.
 */
export function RetrieveDetail({ stage }: { stage: RetrieveStage }) {
  const hits = stage.hits ?? []
  const filterText = formatFilters(stage.filters)

  if (stage.status === 'failed') {
    return <StageNote>{`retrieve failed — ${stage.error ?? 'unknown error'}`}</StageNote>
  }

  return (
    <>
      <KV>
        <Row label="embed model">
          <MonoValue>{stage.embedding_model || '—'}</MonoValue>
        </Row>
        <Row label="filters">
          <MonoValue>{filterText}</MonoValue>
        </Row>
        <Row label="params">
          <MonoValue>
            top_k={stage.top_k} · θ={stage.score_threshold.toFixed(2)} · short_circuit=
            {String(stage.short_circuited)}
          </MonoValue>
        </Row>
      </KV>

      <SubHead>hits · {hits.length}</SubHead>
      {hits.length === 0 ? (
        <EmptyNote>
          {stage.short_circuited
            ? '▢ filters matched zero documents — vector search short-circuited'
            : '▢ no hits above threshold'}
        </EmptyNote>
      ) : (
        <table className="w-full border-collapse mt-3 text-[12.5px]">
          <thead>
            <tr>
              {['score', 'chunk', 'source', 'preview'].map((h) => (
                <th
                  key={h}
                  className="font-mono text-[10px] tracking-[1px] uppercase text-faint text-left px-2 py-[7px] border-b border-line"
                >
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {hits.map((h) => (
              <tr key={h.chunk_id} className="[&>td]:border-b [&>td]:border-line last:[&>td]:border-b-0">
                <td className="px-2 py-[9px] align-middle">
                  <span className="font-mono text-ink tabular-nums flex items-center gap-[9px]">
                    {h.score.toFixed(3)}
                    <ScoreMeter value={h.score} max={0.6} />
                  </span>
                </td>
                <td className="px-2 py-[9px] align-middle font-mono text-[11px] text-dim whitespace-nowrap">
                  {shortId(h.chunk_id)}
                  <span className="text-faint"> ·{h.chunk_index}</span>
                </td>
                <td className="px-2 py-[9px] align-middle font-mono text-[11px] text-dim">
                  {h.source}
                </td>
                <td className="px-2 py-[9px] align-middle text-dim">{cleanPreview(h.preview)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}

/** Render the filters map as `k=v · k=v`, or a placeholder when none applied. */
function formatFilters(filters: RetrieveStage['filters']): string {
  if (!filters) return 'none'
  const entries = Object.entries(filters)
  if (entries.length === 0) return 'none'
  return entries.map(([k, v]) => `${k}=${String(v)}`).join(' · ')
}

/** Collapse newlines in chunk previews so table rows stay single-line-ish. */
function cleanPreview(preview: string): string {
  return preview.replace(/\s+/g, ' ').trim()
}
