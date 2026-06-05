import type { RouteStage } from '../../api/types'
import { Badge } from '../ui'
import { ScoreMeter } from './ScoreMeter'
import { KV, Row, MonoValue, StageNote } from './detailPrimitives'

/**
 * route → strategy chip, confidence + meter, collection, reasoning.
 *
 * The live backend returns route as `skipped` with every field null when
 * routing is disabled, so each cell falls back to a placeholder and the panel
 * shows the skip/failure note instead of an empty grid.
 */
export function RouteDetail({ stage }: { stage: RouteStage }) {
  const hasDetail =
    stage.strategy != null ||
    stage.confidence != null ||
    stage.collection != null ||
    stage.reasoning != null

  if (!hasDetail) {
    return (
      <StageNote>
        {stage.error
          ? `route failed — ${stage.error}`
          : 'router did not run for this query (routing disabled); query passed through unchanged.'}
      </StageNote>
    )
  }

  return (
    <KV>
      <Row label="strategy">
        {stage.strategy ? (
          <Badge tone="signal">{stage.strategy}</Badge>
        ) : (
          <span className="font-mono text-[12.5px] text-faint">—</span>
        )}
      </Row>
      <Row label="confidence">
        {stage.confidence != null ? (
          <span className="font-mono text-[12.5px] inline-flex items-center gap-[9px]">
            {stage.confidence.toFixed(2)}
            <ScoreMeter value={stage.confidence} />
          </span>
        ) : (
          <span className="font-mono text-[12.5px] text-faint">—</span>
        )}
      </Row>
      <Row label="collection">
        <MonoValue>{stage.collection ?? '—'}</MonoValue>
      </Row>
      <Row label="reasoning">{stage.reasoning ?? '—'}</Row>
    </KV>
  )
}
