import { useState } from 'react'
import { DetailDrawer } from '../admin'
import { StageCard } from '../run'
import { KV, Row, MonoValue } from '../run/detailPrimitives'
import { shortId } from '../run/shortId'
import { fmtTimestamp } from '../admin/format'
import { useRun } from '../../api/pipeline'
import { readConfig } from './runConfig'

interface RunReplayProps {
  runId: string
  onClose: () => void
}

/**
 * Replay a stored run — fetches the full `PipelineRun` (stages hydrated from
 * Mongo) and renders the exact same `StageCard` rail the live Run inspector
 * uses, so a historical trace reads identically to a fresh one. Hosted in the
 * shared `DetailDrawer` so it docks like the Jobs/Documents inspectors.
 */
export function RunReplay({ runId, onClose }: RunReplayProps) {
  const { data: run, isLoading, error } = useRun(runId)

  // Local expand/collapse state per stage index, matching the live Run page.
  const [openStages, setOpenStages] = useState<Record<number, boolean>>({})
  const toggle = (i: number) => setOpenStages((prev) => ({ ...prev, [i]: !prev[i] }))

  const cfg = readConfig(run)
  const stages = run?.stages ?? []

  return (
    <DetailDrawer title={`replay · ${shortId(runId)}`} onClose={onClose}>
      {isLoading && <span className="font-mono text-[11px] text-faint">◴ loading trace…</span>}
      {error && (
        <div className="font-mono text-[11.5px] text-danger border border-dashed border-danger/40 rounded-[10px] bg-danger/[0.04] px-[14px] py-3">
          ✕ {(error as Error).message}
        </div>
      )}

      {run && (
        <>
          <div>
            <KV>
              <Row label="query">
                <div className="text-ink text-[13px] leading-relaxed break-words">{run.query}</div>
              </Row>
              <Row label="status">
                <MonoValue>
                  <b className="text-signal">{run.status}</b> · {stages.length} stages ·{' '}
                  {run.total_latency_ms.toFixed(1)} ms
                </MonoValue>
              </Row>
              <Row label="collection">
                <MonoValue>{cfg.collection ?? '—'}</MonoValue>
              </Row>
              <Row label="config">
                <MonoValue>
                  top_k={cfg.top_k ?? '—'} · θ=
                  {cfg.score_threshold != null ? cfg.score_threshold.toFixed(2) : '—'} · rerank=
                  {cfg.rerank_enabled == null ? '—' : String(cfg.rerank_enabled)}
                </MonoValue>
              </Row>
              <Row label="created">
                <MonoValue>{fmtTimestamp(run.created_at)}</MonoValue>
              </Row>
            </KV>
          </div>

          {/* The signal rail — reuses the live inspector's StageCard verbatim. */}
          {stages.length === 0 ? (
            <div className="font-mono text-faint text-[12px] py-6 text-center border border-dashed border-line rounded-[var(--radius)]">
              ▢ no stage traces recorded for this run
            </div>
          ) : (
            <div className="pipe mt-1">
              {stages.map((stage, i) => (
                <StageCard
                  key={`${stage.stage}-${i}`}
                  stage={stage}
                  index={i}
                  open={Boolean(openStages[i])}
                  onToggle={() => toggle(i)}
                />
              ))}
            </div>
          )}
        </>
      )}
    </DetailDrawer>
  )
}
