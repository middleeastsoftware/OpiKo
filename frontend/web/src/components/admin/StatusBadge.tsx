import { Badge } from '../ui'
import { cn } from '../ui/cn'

type Tone = 'default' | 'signal' | 'cyan' | 'amber' | 'danger'

/**
 * Map a backend status string to a console tone. Terminal-success states are
 * lime (the one accent), in-flight states cyan, pending/skipped amber, and
 * failures red. Shared by document lifecycle, job, embedding, and enrichment
 * statuses so the whole admin surface speaks one color language.
 */
const TONE_BY_STATUS: Record<string, Tone> = {
  // document lifecycle
  pending: 'amber',
  loading: 'cyan',
  chunking: 'cyan',
  enriching: 'cyan',
  embedding: 'cyan',
  storing: 'cyan',
  completed: 'signal',
  failed: 'danger',
  // job lifecycle
  queued: 'amber',
  running: 'cyan',
  partial: 'amber',
  cancelled: 'default',
  // chunk embedding / enrichment
  processing: 'cyan',
  skipped: 'default',
}

const DOT_BY_TONE: Record<Tone, string> = {
  signal: 'bg-signal shadow-[0_0_6px_var(--signal)]',
  cyan: 'bg-cyan',
  amber: 'bg-amber',
  danger: 'bg-danger shadow-[0_0_6px_var(--danger)]',
  default: 'bg-faint',
}

interface StatusBadgeProps {
  status: string
  className?: string
}

/** A status dot + mono label pill — the canonical status indicator. */
export function StatusBadge({ status, className }: StatusBadgeProps) {
  const tone = TONE_BY_STATUS[status] ?? 'default'
  return (
    <Badge tone={tone} className={cn('whitespace-nowrap', className)}>
      <span className={cn('w-[7px] h-[7px] rounded-full shrink-0', DOT_BY_TONE[tone])} aria-hidden />
      {status}
    </Badge>
  )
}

/** A bare status dot (no label) for dense table cells. */
export function StatusDotMini({ status, className }: StatusBadgeProps) {
  const tone = TONE_BY_STATUS[status] ?? 'default'
  return (
    <span
      className={cn('inline-block w-[7px] h-[7px] rounded-full', DOT_BY_TONE[tone], className)}
      title={status}
      aria-label={status}
    />
  )
}
