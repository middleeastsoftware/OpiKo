import type { HTMLAttributes } from 'react'
import { cn } from './cn'

type Tone = 'default' | 'signal' | 'cyan' | 'amber' | 'danger'

interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: Tone
}

const base =
  'inline-flex items-center gap-[6px] font-mono text-[11px] px-[9px] py-1 ' +
  'rounded-[7px] border'

const tones: Record<Tone, string> = {
  default: 'text-dim border-line2',
  signal: 'text-signal border-signal-dim',
  cyan: 'text-cyan border-cyan/40',
  amber: 'text-amber border-amber/30',
  danger: 'text-danger border-danger/30',
}

/** Mono tag/pill — mirrors the prototype's `.tag` family. */
export function Badge({ tone = 'default', className, ...props }: BadgeProps) {
  return <span className={cn(base, tones[tone], className)} {...props} />
}
