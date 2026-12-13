import { cn } from '../ui/cn'

interface ScoreMeterProps {
  /** Value to render, e.g. a similarity or confidence score. */
  value: number
  /** Full-scale value the bar fills against (prototype uses 1 or 0.6). */
  max?: number
  className?: string
}

/**
 * The fixed-width signal bar from the prototype's `.bar-meter` — a hairline
 * track with a lime fill. Fill is clamped to a 4% floor so even tiny scores
 * stay visible, matching the prototype's `meter()` helper.
 */
export function ScoreMeter({ value, max = 1, className }: ScoreMeterProps) {
  const pct = Math.min(100, Math.max(4, Math.round((value / max) * 100)))
  return (
    <span
      className={cn(
        'inline-block align-middle w-16 h-[5px] rounded-[3px] bg-line overflow-hidden',
        className,
      )}
    >
      <span
        className="block h-full rounded-[3px] bg-[linear-gradient(90deg,var(--signal-dim),var(--signal))]"
        style={{ width: `${pct}%` }}
      />
    </span>
  )
}
