interface PlaceholderProps {
  title: string
  note?: string
}

/** Empty-state panel matching the prototype's `.empty` dashed well. */
export function Placeholder({ title, note }: PlaceholderProps) {
  return (
    <div>
      <div className="flex items-baseline justify-between mb-4">
        <h2 className="font-mono text-xs tracking-[2px] text-dim font-semibold uppercase m-0">
          {title}
        </h2>
      </div>
      <div className="font-mono text-faint text-[13px] text-center py-[60px] border border-dashed border-line rounded-[var(--radius)]">
        ▢ {note ?? 'not wired yet — scaffold placeholder'}
      </div>
    </div>
  )
}
