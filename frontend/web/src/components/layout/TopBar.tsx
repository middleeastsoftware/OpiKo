import { NavLink } from 'react-router-dom'
import { cn } from '../ui'
import { HealthPill } from './HealthPill'
import { ThemeToggle } from './ThemeToggle'

const NAV = [
  { to: '/', label: 'run', end: true },
  { to: '/runs', label: 'history', end: false },
  { to: '/chat', label: 'chat', end: false },
  { to: '/documents', label: 'documents', end: false },
  { to: '/jobs', label: 'jobs', end: false },
  { to: '/settings', label: 'settings', end: false },
] as const

/** Sticky instrument header — ports the prototype's `header > .bar`. */
export function TopBar() {
  return (
    <header className="sticky top-0 z-10 backdrop-blur-[8px] bg-[linear-gradient(var(--bg),rgba(10,11,12,0.55))] border-b border-line">
      <div className="max-w-[1140px] mx-auto px-7 flex items-center gap-[22px] h-[62px]">
        <div className="flex items-center gap-[11px] font-mono font-semibold tracking-[1px]">
          <span className="signal-beat w-[13px] h-[13px] rounded-full bg-signal shadow-[0_0_0_4px_rgba(198,242,78,0.12),0_0_18px_var(--signal)]" />
          OPIKO
          <small className="text-faint font-normal tracking-[2px] text-[10px] ml-[2px]">
            SIGNAL INSPECTOR
          </small>
        </div>

        <nav className="flex gap-[3px] ml-2">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                cn(
                  'font-mono text-xs no-underline px-3 py-[7px] rounded-lg tracking-[0.3px]',
                  isActive
                    ? 'text-ink bg-panel border border-line'
                    : 'text-dim hover:text-ink',
                )
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="flex-1" />
        <HealthPill />
        <ThemeToggle />
      </div>
    </header>
  )
}
