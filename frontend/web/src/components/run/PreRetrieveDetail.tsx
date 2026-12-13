import type { PreRetrieveStage } from '../../api/types'
import { Badge } from '../ui'
import { KV, Row, MonoValue, SubHead, StageNote } from './detailPrimitives'

/**
 * pre_retrieve → technique chip (+ RRF badge), original query, numbered
 * transformed queries.
 *
 * When the stage is `skipped` the backend echoes the original query as the
 * single "transformed" query and leaves `technique` null. We surface a skip
 * note and only list transforms when they meaningfully expanded the query.
 */
export function PreRetrieveDetail({ stage }: { stage: PreRetrieveStage }) {
  const queries = stage.transformed_queries ?? []
  // A single transform identical to the original means no expansion happened.
  const expanded =
    queries.length > 1 || (queries.length === 1 && queries[0] !== stage.original_query)

  return (
    <>
      <KV>
        <Row label="technique">
          {stage.technique ? (
            <span className="inline-flex flex-wrap gap-2">
              <Badge tone="cyan">{stage.technique}</Badge>
              {stage.rrf_used && <Badge tone="signal">RRF fusion</Badge>}
            </span>
          ) : (
            <span className="font-mono text-[12.5px] text-faint">none · pass-through</span>
          )}
        </Row>
        <Row label="original">
          <MonoValue className="break-words">{stage.original_query || '—'}</MonoValue>
        </Row>
      </KV>

      {!stage.technique && (
        <StageNote>
          {stage.error
            ? `pre-retrieve failed — ${stage.error}`
            : 'query transformation disabled; the original query was retrieved as-is.'}
        </StageNote>
      )}

      {expanded && (
        <>
          <SubHead>transformed queries · {stage.multi_query_count}</SubHead>
          <div className="flex flex-col gap-[5px]">
            {queries.map((q, i) => (
              <div
                key={`${i}-${q}`}
                className="font-mono text-[11px] text-dim border border-line2 rounded-[7px] px-[9px] py-1 flex gap-3"
              >
                <span className="text-signal">{String(i + 1).padStart(2, '0')}</span>
                <span className="break-words">{q}</span>
              </div>
            ))}
          </div>
        </>
      )}
    </>
  )
}
