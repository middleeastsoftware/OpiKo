import { useState } from 'react'
import { Card, CardHeader, CardTitle, CardBody, Button } from '../components/ui'
import { cn } from '../components/ui/cn'
import { Pager } from '../components/admin'
import { shortId } from '../components/run/shortId'
import { RunsTable, RunReplay, CompareView } from '../components/history'
import { useRuns } from '../api/pipeline'

const PAGE_SIZE = 25

/**
 * History — the run ledger and trace replay. Lists every persisted pipeline run
 * (newest first); a row opens its full trace replayed through the live Run
 * inspector's stage cards. Tick two rows to surface a side-by-side compare of
 * their config and per-stage outputs, highlighting exactly what diverged.
 */
export function HistoryPage() {
  const [offset, setOffset] = useState(0)
  // The run open in the replay drawer.
  const [openId, setOpenId] = useState<string | null>(null)
  // Up to two run ids ticked for comparison.
  const [selected, setSelected] = useState<string[]>([])
  // Whether the compare panel is showing (snapshots the two ticked ids).
  const [comparing, setComparing] = useState<[string, string] | null>(null)

  const runs = useRuns({ limit: PAGE_SIZE, offset })

  function toggleCompare(id: string) {
    setSelected((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id)
      if (prev.length >= 2) return prev // guard; the table also disables the 3rd
      return [...prev, id]
    })
  }

  return (
    <div className="flex flex-col gap-[14px]">
      {comparing && (
        <CompareView
          leftId={comparing[0]}
          rightId={comparing[1]}
          onClose={() => setComparing(null)}
        />
      )}

      <Card>
        <CardHeader>
          <CardTitle>history · run ledger</CardTitle>
          <span className="ml-auto font-mono text-[11px] text-faint">GET /pipeline/runs</span>
        </CardHeader>

        <CardBody className="flex flex-col gap-[14px]">
          <CompareBar
            selected={selected}
            onClear={() => setSelected([])}
            onCompare={() => {
              if (selected.length === 2) setComparing([selected[0], selected[1]])
            }}
          />

          <RunsTable
            data={runs.data}
            isLoading={runs.isLoading}
            isFetching={runs.isFetching}
            error={runs.error as Error | null}
            openId={openId}
            selected={selected}
            onOpen={setOpenId}
            onToggleCompare={toggleCompare}
          />

          {runs.data && runs.data.length > 0 && (
            <Pager
              offset={offset}
              limit={PAGE_SIZE}
              count={runs.data.length}
              onPrev={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}
              onNext={() => setOffset((o) => o + PAGE_SIZE)}
            />
          )}
        </CardBody>
      </Card>

      {openId && <RunReplay runId={openId} onClose={() => setOpenId(null)} />}
    </div>
  )
}

/* ------------------------------------------------------------ compare bar -- */

interface CompareBarProps {
  selected: string[]
  onClear: () => void
  onCompare: () => void
}

/** A thin action strip showing the two ticked runs and the compare trigger. */
function CompareBar({ selected, onClear, onCompare }: CompareBarProps) {
  const ready = selected.length === 2
  return (
    <div className="flex items-center gap-3 font-mono text-[11px] text-dim min-h-[30px]">
      <span className="text-faint tracking-[0.5px] uppercase">compare</span>
      <div className="flex items-center gap-2">
        <Slot id={selected[0]} />
        <span className="text-faint">⟷</span>
        <Slot id={selected[1]} />
      </div>
      <span className="flex-1" />
      {selected.length > 0 && (
        <button
          type="button"
          onClick={onClear}
          className="text-dim hover:text-ink cursor-pointer"
        >
          clear
        </button>
      )}
      <Button
        className={cn('!px-[14px] !py-[7px] !text-[11px]', !ready && 'opacity-50')}
        onClick={onCompare}
        disabled={!ready}
      >
        ◳ compare runs
      </Button>
    </div>
  )
}

/** One of the two compare slots — shows a picked run's short id, or an empty well. */
function Slot({ id }: { id: string | undefined }) {
  return (
    <span
      className={cn(
        'inline-flex items-center justify-center min-w-[64px] px-[9px] py-[4px] rounded-[7px] border',
        id ? 'text-signal border-signal-dim bg-signal/[0.06]' : 'text-faint border-dashed border-line',
      )}
    >
      {id ? shortId(id) : 'pick'}
    </span>
  )
}
