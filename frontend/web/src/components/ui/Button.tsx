import type { ButtonHTMLAttributes } from 'react'
import { cn } from './cn'

type Variant = 'signal' | 'ghost' | 'outline'

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
}

const base =
  'font-mono font-semibold inline-flex items-center justify-center gap-2 cursor-pointer ' +
  'transition-[transform,box-shadow,color,border-color] duration-150 disabled:opacity-50 disabled:cursor-default'

const variants: Record<Variant, string> = {
  // The lime "run" button — accent on charcoal ink, soft glow.
  signal:
    'text-[#0a0b0c] bg-signal rounded-[10px] px-[22px] py-3 text-[13px] tracking-[0.5px] ' +
    'shadow-[0_0_24px_-6px_rgba(198,242,78,0.55)] hover:-translate-y-px active:translate-y-0 ' +
    'disabled:shadow-none',
  outline:
    'text-dim bg-panel border border-line rounded-[999px] px-3 py-[7px] text-[11px] ' +
    'hover:text-ink hover:border-line2',
  ghost:
    'text-dim bg-transparent rounded-lg px-3 py-[7px] text-xs tracking-[0.3px] ' +
    'hover:text-ink',
}

export function Button({ variant = 'signal', className, ...props }: ButtonProps) {
  return <button className={cn(base, variants[variant], className)} {...props} />
}
