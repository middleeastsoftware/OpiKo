import type { StageStatus } from '../../api/types'
import { cn } from '../ui/cn'

interface StatusDotProps {
  status: StageStatus
}

/**
 * The pipeline-rail node from the prototype's `.node`. Sits on the signal rail
 * to the left of each stage card and lights by status:
 *   ok      → lime ring + glow
 *   skipped → amber ring
 *   failed  → red ring + glow
 */
const ringByStatus: Record<StageStatus, string> = {
  ok: 'border-signal bg-[#0c1107] shadow-[0_0_0_4px_rgba(198,242,78,0.10),0_0_14px_var(--signal)]',
  skipped: 'border-amber bg-[#120e07]',
  failed: 'border-danger bg-panel shadow-[0_0_12px_var(--danger)]',
}

export function StatusDot({ status }: StatusDotProps) {
  return (
    <span
      className={cn(
        'absolute -left-[35px] top-[18px] w-4 h-4 rounded-full border-2 bg-panel',
        'transition-[border-color,box-shadow,background] duration-300',
        ringByStatus[status],
      )}
      aria-hidden
    />
  )
}
