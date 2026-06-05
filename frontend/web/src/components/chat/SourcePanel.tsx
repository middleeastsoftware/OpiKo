import { useEffect } from 'react'
import type { ContextChunk } from '../../llm/prompt'
import { ScoreMeter } from '../run/ScoreMeter'
import { cn } from '../ui/cn'

interface SourcePanelProps {
  /** The full numbered context for the answer being inspected. */
  context: ContextChunk[]
  /** Citation number to scroll/highlight to, or null for the whole list. */
  activeIndex: number | null
  onClose: () => void
}

/**
 * A right-docked side panel listing every context chunk behind an answer.
 *
 * Opening from a citation chip highlights that chunk; opening from the footer
 * "sources" action shows the whole set. Each row shows the citation number,
 * source path, similarity meter, and full chunk content — the evidence trail
 * for the cited claim. Closes on backdrop click or Escape.
 */
export function SourcePanel({ context, activeIndex, onClose }: SourcePanelProps) {
  // Dismiss on Escape — a panel should never trap the user.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div className="fixed inset-0 z-30 flex justify-end">
      {/* Backdrop — click to dismiss. */}
      <button
        type="button"
        aria-label="close sources"
        onClick={onClose}
        className="absolute inset-0 bg-bg/70 backdrop-blur-[2px] cursor-default"
      />

      <aside className="relative w-[min(460px,90vw)] h-full bg-panel border-l border-line2 overflow-y-auto shadow-[0_0_60px_-12px_rgba(0,0,0,0.6)]">
        <div className="sticky top-0 bg-[linear-gradient(180deg,var(--panel2),var(--panel))] border-b border-line px-[18px] py-[13px] flex items-center gap-[10px]">
          <b className="font-mono text-[11px] tracking-[2px] uppercase text-dim font-semibold">
            sources · {context.length}
          </b>
          <button
            type="button"
            onClick={onClose}
            className="ml-auto font-mono text-[11px] text-dim hover:text-ink cursor-pointer"
          >
            ✕ close
          </button>
        </div>

        <div className="p-[18px] flex flex-col gap-3">
          {context.map((chunk) => (
            <SourceRow
              key={chunk.chunkId}
              chunk={chunk}
              active={chunk.index === activeIndex}
            />
          ))}
        </div>
      </aside>
    </div>
  )
}

function SourceRow({ chunk, active }: { chunk: ContextChunk; active: boolean }) {
  return (
    <div
      className={cn(
        'border rounded-[10px] bg-bg2 p-3 transition-colors',
        active ? 'border-signal-dim shadow-[0_0_0_3px_rgba(198,242,78,0.08)]' : 'border-line',
      )}
    >
      <div className="flex items-center gap-2 mb-2">
        <span
          className={cn(
            'font-mono text-[11px] font-semibold rounded-[6px] px-[7px] py-[2px] border',
            active ? 'text-signal border-signal-dim' : 'text-dim border-line2',
          )}
        >
          [{chunk.index}]
        </span>
        <span className="font-mono text-[11px] text-dim truncate flex-1" title={chunk.source}>
          {chunk.source}
        </span>
        {chunk.score != null && (
          <span className="flex items-center gap-[7px] shrink-0">
            <span className="font-mono text-[11px] text-faint tabular-nums">
              {chunk.score.toFixed(3)}
            </span>
            <ScoreMeter value={chunk.score} max={0.12} />
          </span>
        )}
      </div>
      <p className="font-sans text-[12.5px] leading-[1.6] text-ink/90 m-0 whitespace-pre-wrap">
        {chunk.content.trim()}
      </p>
    </div>
  )
}
