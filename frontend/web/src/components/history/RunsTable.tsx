import { cn } from '../ui/cn'
import { StatusBadge, Table, Th, Td, TableRow, TableState, fmtTimestamp } from '../admin'
import { shortId } from '../run/shortId'
import type { PipelineRun } from '../../api/types'

interface RunsTableProps {
  data: PipelineRun[] | undefined
  isLoading: boolean
  isFetching: boolean
  error: Error | null
  /** The run currently open in the replay drawer (row highlight). */
  openId: string | null
  /** Ids picked for compare (0, 1, or 2). */
  selected: string[]
  /** Open a row's replay drawer. */
  onOpen: (id: string) => void
  /** Toggle a row's compare checkbox. */
  onToggleCompare: (id: string) => void
}

/**
 * The run ledger — every persisted pipeline run, newest first (the API already
 * orders). Mirrors the Jobs ledger grammar (mono cells, hairline rows, tabular
 * numerics) but adds a compare column: tick two rows to diff them. Clicking the
 * row body opens that run's full trace replay.
 */
export function RunsTable({
  data,
  isLoading,
  isFetching,
  error,
  openId,
  selected,
  onOpen,
  onToggleCompare,
}: RunsTableProps) {
  if (isLoading) return <TableState>◴ loading runs…</TableState>
  if (error) {
    return (
      <div className="font-mono text-[13px] text-danger text-center py-[40px] border border-dashed border-danger/40 rounded-[var(--radius)] bg-danger/[0.04]">
        ✕ {error.message}
      </div>
    )
  }
  if (!data || data.length === 0) {
    return <TableState>▢ no pipeline runs yet — run a query to record one</TableState>
  }

  // Block a third tick once two are picked (but always allow un-ticking).
  const atLimit = selected.length >= 2

  return (
    <div className={cn('transition-opacity', isFetching && 'opacity-60')}>
      <Table>
        <thead>
          <tr>
            <Th className="w-[34px]" />
            <Th>id</Th>
            <Th>status</Th>
            <Th>query</Th>
            <Th>collection</Th>
            <Th className="text-right">latency</Th>
            <Th className="text-right">stages</Th>
            <Th>created</Th>
          </tr>
        </thead>
        <tbody>
          {data.map((run) => {
            const id = run.id ?? ''
            const checked = selected.includes(id)
            const disabled = !checked && atLimit
            return (
              <TableRow key={id} active={id === openId} onClick={() => onOpen(id)}>
                <Td
                  className="text-center"
                  // Stop the row's open handler so the checkbox only toggles compare.
                  onClick={(e) => {
                    e.stopPropagation()
                    if (!disabled) onToggleCompare(id)
                  }}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={disabled}
                    readOnly
                    aria-label={`select run ${shortId(id)} to compare`}
                    className={cn(
                      'h-[14px] w-[14px] accent-[var(--signal)] align-middle',
                      disabled ? 'cursor-not-allowed opacity-40' : 'cursor-pointer',
                    )}
                  />
                </Td>
                <Td className="font-mono text-[12px] text-signal">{shortId(id)}</Td>
                <Td>
                  <StatusBadge status={run.status} />
                </Td>
                <Td className="text-[12.5px] text-dim max-w-[300px]">
                  <span className="block truncate" title={run.query}>
                    {run.query}
                  </span>
                </Td>
                <Td className="font-mono text-[12px] text-dim">{run.collection ?? '—'}</Td>
                <Td className="font-mono text-[12px] text-ink text-right tabular-nums whitespace-nowrap">
                  {run.total_latency_ms.toFixed(0)} ms
                </Td>
                <Td className="font-mono text-[12px] text-dim text-right tabular-nums">
                  {run.stages?.length ?? 0}
                </Td>
                <Td className="font-mono text-[11.5px] text-faint whitespace-nowrap">
                  {fmtTimestamp(run.created_at)}
                </Td>
              </TableRow>
            )
          })}
        </tbody>
      </Table>
    </div>
  )
}
