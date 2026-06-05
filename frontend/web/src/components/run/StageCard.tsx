import type { PipelineStage, StageStatus } from '../../api/types'
import { cn } from '../ui/cn'
import { StatusDot } from './StatusDot'
import { RouteDetail } from './RouteDetail'
import { PreRetrieveDetail } from './PreRetrieveDetail'
import { RetrieveDetail } from './RetrieveDetail'
import { RefineDetail } from './RefineDetail'

interface StageCardProps {
  stage: PipelineStage
  index: number
  open: boolean
  onToggle: () => void
}

/** Per-status accent for the status chip in the card header. */
const chipByStatus: Record<StageStatus, string> = {
  ok: 'text-signal bg-signal/[0.08]',
  skipped: 'text-amber bg-amber/[0.08]',
  failed: 'text-danger bg-danger/[0.08]',
}

/**
 * One stage on the vertical signal path: a rail node (`StatusDot`) plus a
 * collapsible card. Header shows the stage name (mono), summary, latency
 * (tabular), a status chip and a caret; the expanded body dispatches to the
 * matching detail panel. Ports the prototype's `.stage` + `.node` + `.card`.
 */
export function StageCard({ stage, index, open, onToggle }: StageCardProps) {
  const dimmed = stage.status === 'skipped'

  return (
    <div
      className="relative mb-[14px] opacity-0 animate-[rise_0.5s_cubic-bezier(0.2,0.7,0.2,1)_forwards]"
      style={{ animationDelay: `${index * 0.12}s` }}
    >
      <StatusDot status={stage.status} />

      <div
        className={cn(
          'border border-line rounded-[var(--radius)] bg-panel overflow-hidden',
          'transition-colors duration-200 hover:border-line2',
          dimmed && 'opacity-70',
        )}
      >
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={open}
          className="w-full flex items-center gap-[14px] px-[18px] py-[15px] cursor-pointer select-none text-left"
        >
          <span className="font-mono text-[11px] text-faint w-[18px]">
            {String(index + 1).padStart(2, '0')}
          </span>
          <span className="font-mono font-semibold text-sm tracking-[0.4px] text-ink">
            {stage.stage}
            <span className="text-[9.5px] tracking-[1.5px] text-faint ml-[9px] uppercase">
              stage
            </span>
          </span>
          <span className="text-dim text-[13px] ml-1 truncate">{stage.summary}</span>
          <span className="flex-1" />
          <span
            className={cn(
              'font-mono text-[10px] tracking-[1px] uppercase px-2 py-[3px] rounded-[6px]',
              chipByStatus[stage.status],
            )}
          >
            {stage.status}
          </span>
          <span className="font-mono text-[12px] text-dim tabular-nums whitespace-nowrap">
            <b className="text-ink">{stage.latency_ms.toFixed(1)}</b> ms
          </span>
          <span
            className={cn(
              'font-mono transition-transform duration-200',
              open ? 'rotate-90 text-signal' : 'text-faint',
            )}
          >
            ▸
          </span>
        </button>

        <div
          className={cn(
            'grid transition-[grid-template-rows] duration-300 ease-[cubic-bezier(0.3,0.7,0.2,1)]',
            open ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]',
          )}
        >
          <div className="overflow-hidden">
            <div className="px-[18px] pb-5 pt-1 border-t border-line">
              <StageDetail stage={stage} />
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

/** Discriminate on `stage.stage` and render the matching detail panel. */
function StageDetail({ stage }: { stage: PipelineStage }) {
  switch (stage.stage) {
    case 'route':
      return <RouteDetail stage={stage} />
    case 'pre_retrieve':
      return <PreRetrieveDetail stage={stage} />
    case 'retrieve':
      return <RetrieveDetail stage={stage} />
    case 'refine':
      return <RefineDetail stage={stage} />
    default:
      return null
  }
}
