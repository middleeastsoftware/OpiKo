import { useHealth, type StoreHealth } from '../../hooks/useHealth'
import { cn } from '../ui'

/** Short labels for the tri-store pill, mapped from backend store names. */
const STORE_LABELS: Record<string, string> = {
  postgresql: 'pg',
  mongodb: 'mongo',
  qdrant: 'qdrant',
  object_store: 's3',
}

function shortLabel(name: string): string {
  return STORE_LABELS[name] ?? name
}

function Dot({ healthy }: { healthy: boolean }) {
  return (
    <span
      className={cn(
        'inline-block w-[7px] h-[7px] rounded-full',
        healthy
          ? 'bg-signal shadow-[0_0_8px_var(--signal)]'
          : 'bg-amber shadow-[0_0_8px_var(--amber)]',
      )}
    />
  )
}

/**
 * Live tri-store health pill, driven by GET /health.
 * Each store renders a green (healthy) / amber (down) dot + mono label,
 * mirroring the prototype's `.health` strip.
 */
export function HealthPill() {
  const { data, isLoading, isError } = useHealth()

  const stores: StoreHealth[] = data?.stores ?? []

  return (
    <div
      title="tri-store health"
      className="flex items-center gap-[9px] font-mono text-[11px] text-dim px-[11px] py-[6px] border border-line rounded-[999px] bg-panel"
    >
      {isLoading && <span className="text-faint">checking…</span>}
      {!isLoading && isError && stores.length === 0 && (
        <>
          <span className="inline-block w-[7px] h-[7px] rounded-full bg-danger shadow-[0_0_8px_var(--danger)]" />
          unreachable
        </>
      )}
      {stores.map((s) => (
        <span key={s.name} className="flex items-center gap-[5px]">
          <Dot healthy={s.healthy} />
          {shortLabel(s.name)}
        </span>
      ))}
    </div>
  )
}
