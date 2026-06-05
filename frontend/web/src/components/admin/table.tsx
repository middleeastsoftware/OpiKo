import type { HTMLAttributes, ReactNode, ThHTMLAttributes, TdHTMLAttributes } from 'react'
import { cn } from '../ui/cn'

/**
 * Mono instrument-console table primitives. Hairline row separators, uppercase
 * faint headers, tabular numerics — the same grammar as the Run inspector's
 * KV grids, scaled up to a scannable data table.
 */

export function Table({ className, ...props }: HTMLAttributes<HTMLTableElement>) {
  return (
    <div className="overflow-x-auto">
      <table className={cn('w-full border-collapse text-left', className)} {...props} />
    </div>
  )
}

export function Th({ className, ...props }: ThHTMLAttributes<HTMLTableCellElement>) {
  return (
    <th
      className={cn(
        'font-mono text-[10px] tracking-[1.5px] uppercase text-faint font-semibold',
        'px-3 py-[10px] border-b border-line whitespace-nowrap',
        className,
      )}
      {...props}
    />
  )
}

export function Td({ className, ...props }: TdHTMLAttributes<HTMLTableCellElement>) {
  return (
    <td
      className={cn('px-3 py-[11px] border-b border-line align-middle', className)}
      {...props}
    />
  )
}

interface RowProps extends HTMLAttributes<HTMLTableRowElement> {
  active?: boolean
}

/** A clickable table row that highlights when its detail drawer is open. */
export function TableRow({ active, className, ...props }: RowProps) {
  return (
    <tr
      className={cn(
        'cursor-pointer transition-colors',
        active ? 'bg-signal/[0.06]' : 'hover:bg-bg2',
        className,
      )}
      {...props}
    />
  )
}

/** Empty / loading / error state shown inside the table body region. */
export function TableState({ children }: { children: ReactNode }) {
  return (
    <div className="font-mono text-faint text-[13px] text-center py-[50px] border border-dashed border-line rounded-[var(--radius)]">
      {children}
    </div>
  )
}

interface PagerProps {
  offset: number
  limit: number
  count: number
  onPrev: () => void
  onNext: () => void
}

/**
 * Offset/limit pager. We don't get a total from the list endpoints, so we
 * infer "has next page" from whether the current page is full (`count === limit`).
 */
export function Pager({ offset, limit, count, onPrev, onNext }: PagerProps) {
  const from = count === 0 ? 0 : offset + 1
  const to = offset + count
  const hasPrev = offset > 0
  const hasNext = count === limit
  return (
    <div className="flex items-center gap-3 pt-[14px] font-mono text-[11px] text-dim">
      <span className="tabular-nums">
        {from}–{to}
      </span>
      <span className="flex-1" />
      <PagerButton disabled={!hasPrev} onClick={onPrev}>
        ◂ prev
      </PagerButton>
      <PagerButton disabled={!hasNext} onClick={onNext}>
        next ▸
      </PagerButton>
    </div>
  )
}

function PagerButton({
  disabled,
  onClick,
  children,
}: {
  disabled: boolean
  onClick: () => void
  children: ReactNode
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className={cn(
        'font-mono text-[11px] px-3 py-[6px] rounded-[8px] border transition-colors',
        disabled
          ? 'text-faint border-line opacity-50 cursor-default'
          : 'text-dim border-line hover:text-ink hover:border-line2 cursor-pointer',
      )}
    >
      {children}
    </button>
  )
}
