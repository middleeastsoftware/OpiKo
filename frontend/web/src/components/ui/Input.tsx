import type { InputHTMLAttributes, ReactNode } from 'react'
import { cn } from './cn'

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  /** Optional leading glyph (e.g. the lime ⌖ target reticle from the prototype). */
  icon?: ReactNode
}

/**
 * Mono query field — sunken bg2 well, hairline border, lime focus ring,
 * matching the prototype's `.qfield`.
 */
export function Input({ icon, className, ...props }: InputProps) {
  return (
    <label
      className={cn(
        'flex items-center gap-[11px] bg-bg2 border border-line rounded-[10px] px-[14px]',
        'focus-within:border-signal-dim focus-within:shadow-[0_0_0_3px_rgba(198,242,78,0.08)]',
        'transition-[border-color,box-shadow] duration-150',
        className,
      )}
    >
      {icon != null && <span className="text-signal font-mono text-sm">{icon}</span>}
      <input
        className={cn(
          'flex-1 bg-transparent border-0 outline-none text-ink',
          'font-mono text-[14.5px] py-[14px] tracking-[0.2px]',
          'placeholder:text-faint',
        )}
        spellCheck={false}
        {...props}
      />
    </label>
  )
}
