import { useThemeStore } from '../../store/theme'
import { Button } from '../ui'

/** Matches the prototype's `.tg` pill — flips dark ⇄ light, persisted. */
export function ThemeToggle() {
  const toggle = useThemeStore((s) => s.toggle)
  return (
    <Button variant="outline" onClick={toggle} aria-label="toggle theme">
      ◐ theme
    </Button>
  )
}
