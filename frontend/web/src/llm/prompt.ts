import type { ChatMessage } from './types'

/**
 * A retrieved context chunk, numbered for citation. The 1-based `index` is what
 * the model cites as `[index]` and what a citation chip maps back to.
 */
export interface ContextChunk {
  /** 1-based citation number shown to the model and rendered in chips. */
  index: number
  /** Source chunk id (for evaluation + chip resolution). */
  chunkId: string
  /** Document source path or URL. */
  source: string
  /** The chunk text the model must answer from. */
  content: string
  /** Optional similarity score, surfaced in the source panel. */
  score?: number
}

/**
 * The grounding instruction: answer strictly from the numbered context, cite
 * every claim, and admit ignorance when the context is insufficient. Kept as a
 * named constant so tests and the eval prompt can reference the exact wording.
 */
export const RAG_SYSTEM_PROMPT =
  'You are OpiKo, a retrieval-augmented assistant. Answer the user ONLY from the ' +
  'numbered context below. Cite every claim with [n] markers matching the context ' +
  'numbers (e.g. "OpiKo uses RAGAS metrics [1][2]."). If the context is ' +
  "insufficient to answer, say you don't know — do not use outside knowledge."

/**
 * Assemble the chat messages for one RAG turn: the grounding system prompt, a
 * numbered context block (`[1] <content>\n\n[2] …`), and the user's question.
 *
 * Optional prior `history` turns are threaded in before the current question so
 * the model has conversational context; the fresh context block is always
 * attached to the latest user message so the answer is grounded in *this*
 * turn's retrieval.
 */
export function buildRagMessages(
  query: string,
  contextChunks: ContextChunk[],
  history: ChatMessage[] = [],
): ChatMessage[] {
  const contextBlock = contextChunks.length
    ? contextChunks
        .map((c) => `[${c.index}] (${c.source})\n${c.content.trim()}`)
        .join('\n\n')
    : '(no context retrieved)'

  const userContent =
    `Context:\n${contextBlock}\n\n` + `Question: ${query.trim()}`

  return [
    { role: 'system', content: RAG_SYSTEM_PROMPT },
    ...history,
    { role: 'user', content: userContent },
  ]
}

/**
 * Extract the set of citation numbers (`[n]`) the model used in an answer.
 *
 * Matches bracketed positive integers, e.g. `[1]`, `[12]`. Comma/range forms
 * like `[1, 2]` are tolerated by also splitting on internal separators. Returns
 * a sorted, de-duplicated list so callers can highlight exactly the cited
 * chunks without worrying about ordering or repeats.
 */
export function parseCitations(answer: string): number[] {
  const found = new Set<number>()
  // Capture the inside of every [...] group, then pull integers out of it.
  const groupRe = /\[([\d\s,;-]+)\]/g
  let match: RegExpExecArray | null
  while ((match = groupRe.exec(answer)) !== null) {
    const inner = match[1]
    for (const numStr of inner.split(/[\s,;-]+/)) {
      const n = Number.parseInt(numStr, 10)
      if (Number.isInteger(n) && n > 0) found.add(n)
    }
  }
  return [...found].sort((a, b) => a - b)
}
