import type { HTMLAttributes, ReactNode } from 'react'
import { cn } from '../ui/cn'

/**
 * Shared layout atoms for the expanded stage detail panels, ported from the
 * prototype's `.kv` grid, `.subh` section labels, and the empty-state line.
 */

/** Two-column key/value grid — `130px 1fr`, mono uppercase keys. */
export function KV({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        'grid grid-cols-[130px_1fr] gap-x-4 gap-y-[6px] text-[13px] mt-[14px]',
        className,
      )}
      {...props}
    />
  )
}

/** A single row in a `KV` grid. */
export function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <div className="font-mono text-[11px] text-faint tracking-[0.5px] uppercase pt-[2px]">
        {label}
      </div>
      <div className="text-ink">{children}</div>
    </>
  )
}

/** Mono value variant used in many KV cells. */
export function MonoValue({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('font-mono text-[12.5px] text-ink', className)} {...props} />
}

/** Uppercase mono section label above tables/lists. */
export function SubHead({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        'font-mono text-[10.5px] tracking-[1.5px] uppercase text-faint mt-5 mb-[9px]',
        className,
      )}
      {...props}
    />
  )
}

/** Inline empty-state note for stages that produced no rows. */
export function EmptyNote({ children }: { children: ReactNode }) {
  return (
    <div className="font-mono text-faint text-[12px] py-3 text-center border border-dashed border-line rounded-[9px] mt-3">
      {children}
    </div>
  )
}

/** A skipped/failed stage with no usable detail payload. */
export function StageNote({ children }: { children: ReactNode }) {
  return <div className="font-mono text-dim text-[12.5px] mt-[14px] leading-relaxed">{children}</div>
}
