import { useEffect, type ReactNode } from 'react'

interface DetailDrawerProps {
  /** Uppercase mono title shown in the sticky header (e.g. `document · f07ce1b7`). */
  title: ReactNode
  /** Optional right-aligned header note (e.g. an action button). */
  headerExtra?: ReactNode
  onClose: () => void
  children: ReactNode
}

/**
 * A right-docked detail panel — the same shell the chat `SourcePanel` uses, so
 * the Documents and Jobs inspectors read as the same product as the Run
 * inspector. Backdrop click or Escape dismisses; the panel scrolls internally.
 */
export function DetailDrawer({ title, headerExtra, onClose, children }: DetailDrawerProps) {
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div className="fixed inset-0 z-30 flex justify-end">
      <button
        type="button"
        aria-label="close detail"
        onClick={onClose}
        className="absolute inset-0 bg-bg/70 backdrop-blur-[2px] cursor-default"
      />

      <aside className="relative w-[min(560px,94vw)] h-full bg-panel border-l border-line2 overflow-y-auto shadow-[0_0_60px_-12px_rgba(0,0,0,0.6)]">
        <div className="sticky top-0 z-10 bg-[linear-gradient(180deg,var(--panel2),var(--panel))] border-b border-line px-[18px] py-[13px] flex items-center gap-[10px]">
          <b className="font-mono text-[11px] tracking-[2px] uppercase text-dim font-semibold truncate">
            {title}
          </b>
          <div className="ml-auto flex items-center gap-3 shrink-0">
            {headerExtra}
            <button
              type="button"
              onClick={onClose}
              className="font-mono text-[11px] text-dim hover:text-ink cursor-pointer"
            >
              ✕ close
            </button>
          </div>
        </div>

        <div className="p-[18px] flex flex-col gap-5">{children}</div>
      </aside>
    </div>
  )
}
