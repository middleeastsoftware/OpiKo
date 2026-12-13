/**
 * Shared display formatters for the admin tables. Kept dependency-free and
 * pure so they're trivially testable and safe to call in render.
 */

/** Compact absolute timestamp: `2026-06-05 14:27:58` (local time). */
export function fmtTimestamp(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const pad = (n: number) => String(n).padStart(2, '0')
  return (
    `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ` +
    `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
  )
}

/** Job duration in seconds → `0.34s` / `1m 12s`. */
export function fmtDuration(seconds: number | null | undefined): string {
  if (seconds == null) return '—'
  if (seconds < 60) return `${seconds.toFixed(2)}s`
  const mins = Math.floor(seconds / 60)
  const rem = Math.round(seconds % 60)
  return `${mins}m ${rem}s`
}

/** Byte count → `1.2 KB` / `3.4 MB`; `—` when unknown. */
export function fmtBytes(bytes: number | null | undefined): string {
  if (bytes == null) return '—'
  if (bytes < 1024) return `${bytes} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let value = bytes / 1024
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit += 1
  }
  return `${value.toFixed(1)} ${units[unit]}`
}

/** Trim a source path to its trailing filename for dense cells (keeps title). */
export function basename(path: string): string {
  const parts = path.split('/')
  return parts[parts.length - 1] || path
}
