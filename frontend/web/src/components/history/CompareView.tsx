import type { ReactNode } from 'react'
import { Card, CardHeader, CardTitle } from '../ui'
import { cn } from '../ui/cn'
import { StatusBadge } from '../admin'
import { shortId } from '../run/shortId'
import { useRun } from '../../api/pipeline'
import type { PipelineRun } from '../../api/types'
import {
  readConfig,
  findStage,
  stageFacts,
  STAGE_ORDER,
  type StageType,
  type StageFacts,
} from './runConfig'

interface CompareViewProps {
  leftId: string
  rightId: string
  onClose: () => void
}

/**
 * Side-by-side diff of two runs. Pulls both full traces, then surfaces where
 * they diverge: the config header (top_k / θ / rerank / collection), the run
 * totals (status / latency), and a stage-by-stage grid (latency + the key
 * outputs per stage type). Any cell that differs between the two runs gets a
 * signal underline + dot so the eye lands on what changed.
 */
export function CompareView({ leftId, rightId, onClose }: CompareViewProps) {
  const left = useRun(leftId)
  const right = useRun(rightId)

  const loading = left.isLoading || right.isLoading
  const err = (left.error ?? right.error) as Error | null

  return (
    <Card className="mb-[14px]">
      <CardHeader>
        <CardTitle>compare · two runs</CardTitle>
        <span className="ml-auto flex items-center gap-3">
          <span className="font-mono text-[11px] text-faint">
            {shortId(leftId)} ⟷ {shortId(rightId)}
          </span>
          <button
            type="button"
            onClick={onClose}
            className="font-mono text-[11px] text-dim hover:text-ink cursor-pointer"
          >
            ✕ close
          </button>
        </span>
      </CardHeader>

      <div className="p-[18px] flex flex-col gap-6">
        {loading && <span className="font-mono text-[12px] text-faint">◴ loading both traces…</span>}
        {err && (
          <div className="font-mono text-[12px] text-danger border border-dashed border-danger/40 rounded-[10px] bg-danger/[0.04] px-[14px] py-3">
            ✕ {err.message}
          </div>
        )}

        {left.data && right.data && (
          <>
            <ColumnHeads a={left.data} b={right.data} />
            <ConfigDiff a={left.data} b={right.data} />
            <StageDiff a={left.data} b={right.data} />
          </>
        )}
      </div>
    </Card>
  )
}

/* ----------------------------------------------------------- column heads -- */

function ColumnHeads({ a, b }: { a: PipelineRun; b: PipelineRun }) {
  return (
    <div className="grid grid-cols-[170px_1fr_1fr] gap-3 items-end">
      <span />
      {[a, b].map((run, i) => (
        <div key={i} className="flex flex-col gap-[6px]">
          <span className="font-mono text-[11px] text-signal">{shortId(run.id ?? '')}</span>
          <span className="text-[12px] text-dim leading-snug line-clamp-2" title={run.query}>
            {run.query}
          </span>
        </div>
      ))}
    </div>
  )
}

/* ------------------------------------------------------------ config diff -- */

function ConfigDiff({ a, b }: { a: PipelineRun; b: PipelineRun }) {
  const ca = readConfig(a)
  const cb = readConfig(b)
  return (
    <Section title="config · totals">
      <DiffRow
        label="status"
        a={<StatusBadge status={a.status} />}
        b={<StatusBadge status={b.status} />}
        differ={a.status !== b.status}
      />
      <DiffRow
        label="total latency"
        a={`${a.total_latency_ms.toFixed(1)} ms`}
        b={`${b.total_latency_ms.toFixed(1)} ms`}
        differ={a.total_latency_ms.toFixed(1) !== b.total_latency_ms.toFixed(1)}
        mono
      />
      <DiffRow label="collection" a={ca.collection ?? '—'} b={cb.collection ?? '—'} differ={ca.collection !== cb.collection} mono />
      <DiffRow label="top_k" a={fmt(ca.top_k)} b={fmt(cb.top_k)} differ={ca.top_k !== cb.top_k} mono />
      <DiffRow
        label="score θ"
        a={ca.score_threshold != null ? ca.score_threshold.toFixed(2) : '—'}
        b={cb.score_threshold != null ? cb.score_threshold.toFixed(2) : '—'}
        differ={ca.score_threshold !== cb.score_threshold}
        mono
      />
      <DiffRow
        label="rerank"
        a={ca.rerank_enabled == null ? '—' : String(ca.rerank_enabled)}
        b={cb.rerank_enabled == null ? '—' : String(cb.rerank_enabled)}
        differ={ca.rerank_enabled !== cb.rerank_enabled}
        mono
      />
    </Section>
  )
}

/* ------------------------------------------------------------- stage diff -- */

function StageDiff({ a, b }: { a: PipelineRun; b: PipelineRun }) {
  return (
    <Section title="stages · side by side">
      {STAGE_ORDER.map((type) => (
        <StageBlock key={type} type={type} a={a} b={b} />
      ))}
    </Section>
  )
}

/** One stage type's comparison: a header band + its per-field diff rows. */
function StageBlock({ type, a, b }: { type: StageType; a: PipelineRun; b: PipelineRun }) {
  const fa = stageFacts(findStage(a, type))
  const fb = stageFacts(findStage(b, type))

  // Neither run ran this stage → omit the block entirely.
  if (!fa && !fb) return null

  return (
    <div className="mt-1">
      <div className="grid grid-cols-[170px_1fr_1fr] gap-3 items-center py-[7px] border-y border-line bg-bg2/40">
        <span className="font-mono text-[11px] tracking-[1px] uppercase text-dim font-semibold">
          {type}
        </span>
        <StagePresence f={fa} />
        <StagePresence f={fb} />
      </div>

      <DiffRow
        label="latency"
        a={fa ? `${fa.latency_ms.toFixed(1)} ms` : '—'}
        b={fb ? `${fb.latency_ms.toFixed(1)} ms` : '—'}
        differ={latencyDiffer(fa, fb)}
        mono
      />
      <DiffRow label="summary" a={fa?.summary ?? '—'} b={fb?.summary ?? '—'} differ={fa?.summary !== fb?.summary} />

      {(type === 'retrieve') && (
        <>
          <DiffRow label="hits" a={fmt(fa?.hits)} b={fmt(fb?.hits)} differ={diff(fa?.hits, fb?.hits)} mono />
          <DiffRow
            label="top score"
            a={score(fa?.topScore)}
            b={score(fb?.topScore)}
            differ={score(fa?.topScore) !== score(fb?.topScore)}
            mono
          />
          <DiffRow
            label="short-circuit"
            a={fmtBool(fa?.shortCircuited)}
            b={fmtBool(fb?.shortCircuited)}
            differ={diff(fa?.shortCircuited, fb?.shortCircuited)}
            mono
          />
        </>
      )}

      {type === 'refine' && (
        <>
          <DiffRow label="ranked" a={fmt(fa?.ranked)} b={fmt(fb?.ranked)} differ={diff(fa?.ranked, fb?.ranked)} mono />
          <DiffRow label="dropped" a={fmt(fa?.dropped)} b={fmt(fb?.dropped)} differ={diff(fa?.dropped, fb?.dropped)} mono />
          <DiffRow
            label="reranker"
            a={fa?.rerankProvider ?? '—'}
            b={fb?.rerankProvider ?? '—'}
            differ={diff(fa?.rerankProvider, fb?.rerankProvider)}
            mono
          />
        </>
      )}
    </div>
  )
}

/** Status chip for a stage column, or a faint "did not run" marker. */
function StagePresence({ f }: { f: StageFacts | null }) {
  if (!f) return <span className="font-mono text-[11px] text-faint">did not run</span>
  return <StatusBadge status={f.status} />
}

/* ----------------------------------------------------------------- atoms -- */

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <div className="font-mono text-[10.5px] tracking-[1.5px] uppercase text-faint mb-2">
        {title}
      </div>
      <div className="flex flex-col">{children}</div>
    </div>
  )
}

interface DiffRowProps {
  label: string
  a: ReactNode
  b: ReactNode
  differ: boolean
  mono?: boolean
}

/**
 * A three-column row: label · run-A value · run-B value. When the two values
 * differ, both cells get the signal accent (tint + left rule) and a dot prefix,
 * so divergences are scannable down the column.
 */
function DiffRow({ label, a, b, differ, mono }: DiffRowProps) {
  const cell = cn(
    'px-[10px] py-[7px] rounded-[7px] text-[12.5px]',
    mono && 'font-mono text-[12px] tabular-nums',
    differ ? 'bg-signal/[0.07] text-ink border-l-2 border-signal-dim' : 'text-dim',
  )
  return (
    <div className="grid grid-cols-[170px_1fr_1fr] gap-3 items-center">
      <span className="font-mono text-[11px] text-faint tracking-[0.5px] uppercase">{label}</span>
      <span className={cell}>
        {differ && <span className="text-signal mr-[6px]">◆</span>}
        {a}
      </span>
      <span className={cell}>
        {differ && <span className="text-signal mr-[6px]">◆</span>}
        {b}
      </span>
    </div>
  )
}

/* --------------------------------------------------------------- helpers -- */

function fmt(v: number | null | undefined): string {
  return v == null ? '—' : String(v)
}
function fmtBool(v: boolean | null | undefined): string {
  return v == null ? '—' : String(v)
}
function score(v: number | null | undefined): string {
  return v == null ? '—' : v.toFixed(3)
}
/** Round latencies to 1dp before comparing so float noise doesn't flag a diff. */
function latencyDiffer(a: StageFacts | null, b: StageFacts | null): boolean {
  const la = a ? a.latency_ms.toFixed(1) : null
  const lb = b ? b.latency_ms.toFixed(1) : null
  return la !== lb
}
function diff<T>(a: T | null | undefined, b: T | null | undefined): boolean {
  return (a ?? null) !== (b ?? null)
}
