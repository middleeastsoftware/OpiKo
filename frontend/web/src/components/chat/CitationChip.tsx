import { Fragment } from 'react'
import type { ContextChunk } from '../../llm/prompt'
import { cn } from '../ui/cn'

interface CitationChipProps {
  index: number
  /** The chunk this citation resolves to, if it exists in the context. */
  chunk?: ContextChunk
  onClick: (index: number) => void
}

/**
 * An inline `[n]` citation marker rendered as a clickable chip.
 *
 * A resolved citation (its number maps to a real context chunk) is lime and
 * interactive — clicking opens that chunk in the source panel, hovering surfaces
 * its source. An unresolved citation (the model cited a number with no matching
 * chunk) is muted and shown with a caret to signal the mismatch.
 */
export function CitationChip({ index, chunk, onClick }: CitationChipProps) {
  const resolved = chunk != null
  return (
    <button
      type="button"
      onClick={() => resolved && onClick(index)}
      disabled={!resolved}
      title={resolved ? `[${index}] ${chunk!.source}` : `[${index}] — no matching context chunk`}
      className={cn(
        'inline-flex items-center align-baseline font-mono text-[10.5px] font-semibold',
        'rounded-[5px] px-[5px] py-[1px] mx-[1px] border translate-y-[-1px] transition-colors',
        resolved
          ? 'text-signal border-signal-dim hover:bg-signal/10 cursor-pointer'
          : 'text-faint border-line2 cursor-default',
      )}
    >
      {resolved ? index : `${index}⚠`}
    </button>
  )
}

interface AnswerTextProps {
  /** The assistant answer, possibly mid-stream. */
  text: string
  /** Numbered context, used to resolve each `[n]` marker. */
  context: ContextChunk[]
  /** Open the source panel focused on citation `index`. */
  onCite: (index: number) => void
}

/**
 * Render answer text with `[n]` markers replaced by interactive citation chips.
 *
 * Splits the text on citation markers and interleaves chips, preserving all
 * surrounding prose (including whitespace) so streaming output stays readable.
 * Each chip resolves its number against the context for click/hover behaviour.
 */
export function AnswerText({ text, context, onCite }: AnswerTextProps) {
  const byIndex = new Map(context.map((c) => [c.index, c]))
  const nodes: React.ReactNode[] = []
  let lastEnd = 0
  let key = 0

  // matchAll uses a local regex iterator — no shared mutable `lastIndex`.
  for (const match of text.matchAll(/\[(\d+)\]/g)) {
    const marker = match[0]
    const start = match.index
    if (start > lastEnd) {
      nodes.push(<Fragment key={`s${key}`}>{text.slice(lastEnd, start)}</Fragment>)
      key += 1
    }
    const index = Number.parseInt(match[1], 10)
    nodes.push(
      <CitationChip
        key={`c${key}`}
        index={index}
        chunk={byIndex.get(index)}
        onClick={onCite}
      />,
    )
    key += 1
    lastEnd = start + marker.length
  }
  if (lastEnd < text.length) {
    nodes.push(<Fragment key={`s${key}`}>{text.slice(lastEnd)}</Fragment>)
  }

  return <>{nodes}</>
}
