import type { AssistantTurn, ChatTurn } from './types'
import { AnswerText } from './CitationChip'
import { EvalScores } from './EvalScores'
import { cn } from '../ui/cn'

interface MessageBubbleProps {
  turn: ChatTurn
  /** Open the source panel for this answer, optionally focused on a citation. */
  onOpenSources: (turn: AssistantTurn, citationIndex: number | null) => void
  /** Navigate to the Run inspector, prefilled with this turn's query. */
  onViewTrace: (turn: AssistantTurn) => void
  /** Kick off a server-side evaluation of this answer. */
  onEvaluate: (turn: AssistantTurn) => void
}

/**
 * One conversation turn. User turns are right-aligned plain bubbles; assistant
 * turns are left-aligned panels carrying the streamed answer with inline
 * citation chips, a footer action row (sources · view trace · evaluate), and
 * the eval score strip once evaluation has run.
 */
export function MessageBubble({
  turn,
  onOpenSources,
  onViewTrace,
  onEvaluate,
}: MessageBubbleProps) {
  if (turn.role === 'user') {
    return (
      <div className="flex justify-end">
        <div className="max-w-[78%] bg-bg2 border border-line rounded-[12px] rounded-tr-[4px] px-[15px] py-[11px]">
          <p className="font-sans text-[14px] leading-[1.55] text-ink m-0 whitespace-pre-wrap">
            {turn.content}
          </p>
        </div>
      </div>
    )
  }

  return <AssistantBubble turn={turn} onOpenSources={onOpenSources} onViewTrace={onViewTrace} onEvaluate={onEvaluate} />
}

function AssistantBubble({
  turn,
  onOpenSources,
  onViewTrace,
  onEvaluate,
}: {
  turn: AssistantTurn
  onOpenSources: (turn: AssistantTurn, citationIndex: number | null) => void
  onViewTrace: (turn: AssistantTurn) => void
  onEvaluate: (turn: AssistantTurn) => void
}) {
  const retrieving = turn.status === 'retrieving'
  const streaming = turn.status === 'streaming'
  const errored = turn.status === 'error'
  const done = turn.status === 'done'

  return (
    <div className="flex justify-start">
      <div className="max-w-[88%] w-full">
        <div
          className={cn(
            'border rounded-[12px] rounded-tl-[4px] bg-panel px-[16px] py-[13px]',
            errored ? 'border-danger/40 bg-danger/[0.04]' : 'border-line',
          )}
        >
          {/* signal label + live status */}
          <div className="flex items-center gap-2 mb-[9px]">
            <span className="w-[7px] h-[7px] rounded-full bg-signal shadow-[0_0_8px_var(--signal)]" />
            <span className="font-mono text-[10px] tracking-[2px] uppercase text-faint">
              opiko
            </span>
            <span className="font-mono text-[10px] text-faint ml-auto">
              {retrieving && '◴ retrieving context…'}
              {streaming && '▸ generating…'}
              {done && `${turn.context.length} chunks`}
              {errored && 'failed'}
            </span>
          </div>

          {/* answer body */}
          {errored ? (
            <p className="font-mono text-[12.5px] text-danger m-0">✕ {turn.error}</p>
          ) : retrieving && !turn.content ? (
            <p className="font-mono text-[12.5px] text-faint m-0">
              ▸ searching <b className="text-dim">{turn.collection || 'all collections'}</b> for context…
            </p>
          ) : (
            <p className="font-sans text-[14px] leading-[1.68] text-ink m-0 whitespace-pre-wrap">
              <AnswerText
                text={turn.content}
                context={turn.context}
                onCite={(i) => onOpenSources(turn, i)}
              />
              {streaming && <Caret />}
            </p>
          )}

          {/* eval scores, once run */}
          {turn.evalResult && <EvalScores result={turn.evalResult} />}
          {turn.evalError && (
            <p className="font-mono text-[11px] text-danger mt-2 m-0">
              ✕ eval failed — {turn.evalError}
            </p>
          )}
        </div>

        {/* footer action row — only once the answer has fully landed */}
        {done && (
          <div className="flex items-center gap-[10px] mt-[7px] px-1 flex-wrap">
            {turn.context.length > 0 && (
              <FooterAction onClick={() => onOpenSources(turn, null)}>
                ◫ sources · {turn.context.length}
              </FooterAction>
            )}
            <FooterAction onClick={() => onViewTrace(turn)}>⌖ view trace</FooterAction>
            <FooterAction
              onClick={() => onEvaluate(turn)}
              disabled={turn.evaluating}
            >
              {turn.evaluating ? '◴ evaluating…' : turn.evalResult ? '↻ re-evaluate' : '⊹ evaluate'}
            </FooterAction>
          </div>
        )}
      </div>
    </div>
  )
}

/** A mono ghost button for the per-answer footer row. */
function FooterAction({
  children,
  onClick,
  disabled,
}: {
  children: React.ReactNode
  onClick: () => void
  disabled?: boolean
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className={cn(
        'font-mono text-[11px] text-dim hover:text-ink transition-colors cursor-pointer',
        'disabled:opacity-50 disabled:cursor-default',
      )}
    >
      {children}
    </button>
  )
}

/** The blinking lime cursor shown at the tail of a streaming answer. */
function Caret() {
  return (
    <span className="inline-block w-[7px] h-[14px] align-text-bottom ml-[2px] bg-signal animate-pulse" />
  )
}
