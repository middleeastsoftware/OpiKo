import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Button, Card, CardHeader, CardTitle, Input } from '../components/ui'
import { cn } from '../components/ui/cn'
import { StageCard } from '../components/run'
import { useRunPipeline } from '../api/pipeline'
import type { PipelineRun } from '../api/types'
import { shortId } from '../components/run/shortId'

/**
 * Run page — the pipeline step inspector. A query is a signal that travels
 * route → pre_retrieve → retrieve → refine; each stage lights up on the rail
 * and expands to reveal its trace. Ports the prototype's Signal Inspector.
 */
export function RunPage() {
  // "View trace" from the Chat page deep-links here as `/?q=…&collection=…`.
  // Read those params once (before any render commits) so the console prefills
  // from them via lazy initializers — no setState-in-effect needed.
  const [searchParams, setParams] = useSearchParams()
  // Snapshot the deep-link params at mount via lazy state initializers so the
  // console prefills from them exactly once; later edits/clears don't reset.
  const [deepLink] = useState(() => ({
    q: searchParams.get('q'),
    collection: searchParams.get('collection'),
  }))

  const [query, setQuery] = useState(
    deepLink.q ?? 'What metrics does OpiKo use to evaluate response quality?',
  )
  const [collection, setCollection] = useState(deepLink.collection ?? 'verify')
  const [topK, setTopK] = useState(5)
  const [threshold, setThreshold] = useState(0.3)
  const [rerank, setRerank] = useState(true)

  // Which stage cards are expanded, keyed by index.
  const [openStages, setOpenStages] = useState<Record<number, boolean>>({})

  const runMutation = useRunPipeline()
  const run = runMutation.data

  function submit() {
    if (!query.trim() || runMutation.isPending) return
    runMutation.mutate(
      {
        query: query.trim(),
        collection: collection.trim() || null,
        top_k: topK,
        score_threshold: threshold,
        rerank_enabled: rerank,
      },
      {
        // On a fresh run, auto-open the deepest successful stage (refine when
        // it ran, else the last `ok` stage) — the signal's destination.
        onSuccess: (data) => setOpenStages(lastOkStage(data)),
      },
    )
  }

  // When deep-linked with `?q=…`, auto-run that query once so the user lands on
  // the live pipeline trace. The effect only fires the mutation (whose setState
  // lives in an onSuccess callback) and clears the URL params — no synchronous
  // setState in the effect body.
  const autoRan = useRef(false)
  useEffect(() => {
    const q = deepLink.q
    if (!q || autoRan.current) return
    autoRan.current = true

    const col = deepLink.collection
    // Clear the params so a refresh doesn't re-trigger; keep history clean.
    setParams({}, { replace: true })

    runMutation.mutate(
      {
        query: q,
        collection: col?.trim() ? col.trim() : null,
        top_k: topK,
        score_threshold: threshold,
        rerank_enabled: rerank,
      },
      { onSuccess: (data) => setOpenStages(lastOkStage(data)) },
    )
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <div>
      <QueryConsole
        query={query}
        setQuery={setQuery}
        collection={collection}
        setCollection={setCollection}
        topK={topK}
        setTopK={setTopK}
        threshold={threshold}
        setThreshold={setThreshold}
        rerank={rerank}
        setRerank={setRerank}
        onRun={submit}
        running={runMutation.isPending}
        runId={run?.id}
      />

      <RunHeader run={run} pending={runMutation.isPending} />

      <RunBody
        run={run}
        pending={runMutation.isPending}
        error={runMutation.error}
        openStages={openStages}
        onToggle={(i) => setOpenStages((prev) => ({ ...prev, [i]: !prev[i] }))}
      />
    </div>
  )
}

/* ---------------------------------------------------------------- console -- */

interface ConsoleProps {
  query: string
  setQuery: (v: string) => void
  collection: string
  setCollection: (v: string) => void
  topK: number
  setTopK: (v: number) => void
  threshold: number
  setThreshold: (v: number) => void
  rerank: boolean
  setRerank: (v: boolean) => void
  onRun: () => void
  running: boolean
  runId?: string
}

function QueryConsole(p: ConsoleProps) {
  return (
    <Card className="bg-[linear-gradient(180deg,var(--panel2),var(--panel))] mb-[14px]">
      <CardHeader>
        <CardTitle>query · console</CardTitle>
        <span className="ml-auto font-mono text-[11px] text-faint">
          {p.runId ? `run_id ⟶ ${shortId(p.runId)}` : 'run_id ⟶ generated on execute'}
        </span>
      </CardHeader>

      <div className="px-[18px] py-4">
        <Input
          icon="⌖"
          value={p.query}
          onChange={(e) => p.setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') p.onRun()
          }}
          placeholder="ask a question…"
        />
      </div>

      <div className="flex gap-2 items-center px-[18px] pb-4 flex-wrap">
        <FieldChip label="collection">
          <input
            value={p.collection}
            onChange={(e) => p.setCollection(e.target.value)}
            spellCheck={false}
            className="bg-transparent border-0 outline-none text-ink font-semibold font-mono w-[72px]"
          />
        </FieldChip>
        <FieldChip label="top_k">
          <input
            type="number"
            min={1}
            max={50}
            value={p.topK}
            onChange={(e) => p.setTopK(clampInt(e.target.value, 1, 50, 5))}
            className="bg-transparent border-0 outline-none text-ink font-semibold font-mono w-[40px] [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none"
          />
        </FieldChip>
        <FieldChip label="threshold">
          <input
            type="number"
            min={0}
            max={1}
            step={0.05}
            value={p.threshold}
            onChange={(e) => p.setThreshold(clampFloat(e.target.value, 0, 1, 0.3))}
            className="bg-transparent border-0 outline-none text-ink font-semibold font-mono w-[52px] [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none"
          />
        </FieldChip>

        <ToggleChip label="rerank" on={p.rerank} onClick={() => p.setRerank(!p.rerank)} />

        <Button className="ml-auto" onClick={p.onRun} disabled={p.running || !p.query.trim()}>
          {p.running ? '◴ tracing…' : '▸ run pipeline'}
        </Button>
      </div>
    </Card>
  )
}

/** A mono control chip with a label and an inline editable value (`.chip`). */
function FieldChip({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <span className="font-mono text-[11px] text-dim bg-bg2 border border-line rounded-[8px] px-[11px] py-2 flex gap-2 items-center focus-within:border-signal-dim">
      {label}
      {children}
    </span>
  )
}

/** A sliding on/off toggle chip (`.chip.t`). */
function ToggleChip({ label, on, onClick }: { label: string; on: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={on}
      className={cn(
        'font-mono text-[11px] bg-bg2 border border-line rounded-[8px] px-[11px] py-2',
        'flex gap-2 items-center cursor-pointer select-none',
        on ? 'text-ink' : 'text-dim',
      )}
    >
      <span
        className={cn(
          'relative w-[26px] h-[15px] rounded-full transition-colors duration-200',
          on ? 'bg-signal-dim' : 'bg-line2',
        )}
      >
        <span
          className={cn(
            'absolute top-[2px] w-[11px] h-[11px] rounded-full transition-all duration-200',
            on ? 'left-[13px] bg-signal' : 'left-[2px] bg-faint',
          )}
        />
      </span>
      {label}
    </button>
  )
}

/* ----------------------------------------------------------------- header -- */

function RunHeader({ run, pending }: { run?: PipelineRun; pending: boolean }) {
  return (
    <div className="flex items-baseline justify-between mt-7 mb-4 px-[2px]">
      <h2 className="font-mono text-xs tracking-[2px] text-dim font-semibold uppercase m-0">
        pipeline trace
      </h2>
      <div className="font-mono text-[11px] text-faint">
        {pending && 'tracing signal…'}
        {!pending && run && (
          <>
            run · <b className="text-signal">{run.status}</b> · {run.stages?.length ?? 0} stages ·{' '}
            {run.total_latency_ms.toFixed(1)} ms
          </>
        )}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------- body -- */

interface BodyProps {
  run?: PipelineRun
  pending: boolean
  error: Error | null
  openStages: Record<number, boolean>
  onToggle: (index: number) => void
}

function RunBody({ run, pending, error, openStages, onToggle }: BodyProps) {
  if (pending) {
    // Loading: an empty rail with the travelling pulse animation.
    return (
      <div className="pipe live min-h-[180px] mb-20">
        <div className="font-mono text-faint text-[13px] pt-[60px] pl-1">
          ▸ tracing query through route → pre_retrieve → retrieve → refine…
        </div>
      </div>
    )
  }

  if (error) {
    return (
      <div className="font-mono text-[13px] text-danger text-center py-[60px] border border-dashed border-danger/40 rounded-[var(--radius)] bg-danger/[0.04]">
        ✕ pipeline run failed — {error.message}
      </div>
    )
  }

  if (!run?.stages?.length) {
    return (
      <div className="font-mono text-faint text-[13px] text-center py-[60px] border border-dashed border-line rounded-[var(--radius)]">
        ▢ no signal — hit{' '}
        <b className="text-signal">run pipeline</b> to trace a query through route → pre_retrieve →
        retrieve → refine
      </div>
    )
  }

  return (
    <div className="pipe mb-20">
      {run.stages.map((stage, i) => (
        <StageCard
          key={`${stage.stage}-${i}`}
          stage={stage}
          index={i}
          open={Boolean(openStages[i])}
          onToggle={() => onToggle(i)}
        />
      ))}
    </div>
  )
}

/* ----------------------------------------------------------------- helpers -- */

/** Index of the deepest `ok` stage, as an open-state map (empty if none ran). */
function lastOkStage(run: PipelineRun): Record<number, boolean> {
  let target = -1
  run.stages?.forEach((s, i) => {
    if (s.status === 'ok') target = i
  })
  return target >= 0 ? { [target]: true } : {}
}

function clampInt(raw: string, min: number, max: number, fallback: number): number {
  const n = Number.parseInt(raw, 10)
  if (Number.isNaN(n)) return fallback
  return Math.min(max, Math.max(min, n))
}

function clampFloat(raw: string, min: number, max: number, fallback: number): number {
  const n = Number.parseFloat(raw)
  if (Number.isNaN(n)) return fallback
  return Math.min(max, Math.max(min, n))
}
