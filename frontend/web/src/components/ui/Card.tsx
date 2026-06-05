import type { HTMLAttributes } from 'react'
import { cn } from './cn'

/** Panel card — hairline border, token radius, hover lifts the border. */
export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        'border border-line rounded-[var(--radius)] bg-panel overflow-hidden',
        'transition-colors duration-200 hover:border-line2',
        className,
      )}
      {...props}
    />
  )
}

/** Uppercase mono section header, matching the prototype's `.console .head b`. */
export function CardHeader({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        'flex items-center gap-[10px] px-[18px] py-[13px] border-b border-line',
        className,
      )}
      {...props}
    />
  )
}

export function CardTitle({ className, ...props }: HTMLAttributes<HTMLElement>) {
  return (
    <b
      className={cn(
        'font-mono text-[11px] tracking-[2px] uppercase text-dim font-semibold',
        className,
      )}
      {...props}
    />
  )
}

export function CardBody({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('p-[18px]', className)} {...props} />
}
