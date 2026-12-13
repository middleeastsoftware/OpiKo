import type { ContextChunk } from '../../llm/prompt'
import type { EvalResult } from '../../api/evaluate'

/** A user turn in the conversation. */
export interface UserTurn {
  id: string
  role: 'user'
  content: string
}

/**
 * An assistant turn. Carries the streamed answer, the context it was grounded
 * in (for citation chips + the source panel), and the lifecycle status so the
 * UI can show streaming / error states. `evalResult` is filled lazily when the
 * user clicks "evaluate".
 */
export interface AssistantTurn {
  id: string
  role: 'assistant'
  /** The originating user question — used for "view trace" + evaluation. */
  query: string
  /** Collection the context was retrieved from (for re-running the trace). */
  collection: string
  /** The (streaming) answer text. */
  content: string
  /** Numbered context chunks this answer was grounded in. */
  context: ContextChunk[]
  status: 'retrieving' | 'streaming' | 'done' | 'error'
  /** Error message when `status === 'error'`. */
  error?: string
  /** RAGAS + citation eval result, once "evaluate" has been run. */
  evalResult?: EvalResult
  /** True while an evaluation request is in flight. */
  evaluating?: boolean
  /** Error message from a failed evaluation. */
  evalError?: string
}

/** One conversation turn. */
export type ChatTurn = UserTurn | AssistantTurn
