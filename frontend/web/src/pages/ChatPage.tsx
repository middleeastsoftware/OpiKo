import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Button, Card, CardHeader, CardTitle } from '../components/ui'
import { cn } from '../components/ui/cn'
import { MessageBubble, SourcePanel } from '../components/chat'
import type { AssistantTurn, ChatTurn } from '../components/chat'
import { searchContext } from '../api/retrieve'
import { useEvaluate } from '../api/evaluate'
import { buildRagMessages, type ContextChunk } from '../llm/prompt'
import { streamChat, type ChatMessage } from '../llm'
import { selectLLMConfig, useLLMStore } from '../store/llm'

/**
 * Chat — OpiKo's question→answer surface.
 *
 * A turn: retrieve context server-side (route→pre_retrieve→retrieve→refine via
 * POST /retrieve/search), assemble a grounded RAG prompt, stream the answer from
 * the client-side LLM, and render `[n]` markers as citation chips that map back
 * to the retrieved chunks. Each answer offers "view trace" (Run inspector) and
 * "evaluate" (server-side RAGAS). Single conversation; state lives here.
 */
export function ChatPage() {
  const [turns, setTurns] = useState<ChatTurn[]>([])
  const [input, setInput] = useState('')
  const [collection, setCollection] = useState('verify')
  const [topK, setTopK] = useState(5)
  const [busy, setBusy] = useState(false)

  // Source panel state — which answer's sources, focused on which citation.
  const [panel, setPanel] = useState<{ context: ContextChunk[]; index: number | null } | null>(null)

  const navigate = useNavigate()
  const apiKey = useLLMStore((s) => s.apiKey)
  const provider = useLLMStore((s) => s.provider)
  // Ollama is key-free; only OpenAI requires a key to generate.
  const keyMissing = provider === 'openai' && !apiKey.trim()

  const evaluateMutation = useEvaluate()

  // Auto-scroll the transcript to the newest token as answers stream in.
  const endRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [turns])

  /** Patch a single assistant turn by id (immutably). */
  const patchAssistant = useCallback(
    (id: string, patch: Partial<AssistantTurn>) => {
      setTurns((prev) =>
        prev.map((t) =>
          t.id === id && t.role === 'assistant' ? { ...t, ...patch } : t,
        ),
      )
    },
    [],
  )

  async function send() {
    const query = input.trim()
    if (!query || busy || keyMissing) return

    const userTurn: ChatTurn = { id: uid(), role: 'user', content: query }
    const assistantId = uid()
    const assistantTurn: AssistantTurn = {
      id: assistantId,
      role: 'assistant',
      query,
      collection,
      content: '',
      context: [],
      status: 'retrieving',
    }

    // Prior turns become conversation history for the model (before this turn).
    const history = toHistory(turns)

    setTurns((prev) => [...prev, userTurn, assistantTurn])
    setInput('')
    setBusy(true)

    try {
      // 1. Retrieve context (server runs the full retrieve pipeline).
      const response = await searchContext({ query, collection, topK })
      const context: ContextChunk[] = response.results.map((r, i) => ({
        index: i + 1,
        chunkId: r.chunk_id,
        source: r.source,
        content: r.content,
        score: r.score,
      }))
      patchAssistant(assistantId, { context, status: 'streaming' })

      // 2. Assemble the grounded prompt and stream the answer.
      const messages = buildRagMessages(query, context, history)
      const config = selectLLMConfig(useLLMStore.getState())
      let answer = ''
      for await (const token of streamChat(config, messages)) {
        answer += token
        patchAssistant(assistantId, { content: answer })
      }
      patchAssistant(assistantId, { status: 'done' })
    } catch (err) {
      patchAssistant(assistantId, {
        status: 'error',
        error: err instanceof Error ? err.message : String(err),
      })
    } finally {
      setBusy(false)
    }
  }

  function openSources(turn: AssistantTurn, citationIndex: number | null) {
    setPanel({ context: turn.context, index: citationIndex })
  }

  function viewTrace(turn: AssistantTurn) {
    // The Run inspector reads `?q=` (and optional `?collection=`) to prefill
    // and auto-run — see RunPage. This re-traces the same query through the
    // pipeline so the user can inspect every stage.
    const params = new URLSearchParams({ q: turn.query })
    if (turn.collection) params.set('collection', turn.collection)
    navigate(`/?${params.toString()}`)
  }

  function evaluate(turn: AssistantTurn) {
    if (turn.evaluating) return
    patchAssistant(turn.id, { evaluating: true, evalError: undefined })
    evaluateMutation.mutate(
      {
        query_text: turn.query,
        answer: turn.content,
        context_chunks: turn.context.map((c) => ({
          chunk_id: c.chunkId,
          content: c.content,
          source: c.source,
        })),
      },
      {
        onSuccess: (result) =>
          patchAssistant(turn.id, { evalResult: result, evaluating: false }),
        onError: (err) =>
          patchAssistant(turn.id, {
            evaluating: false,
            evalError: err instanceof Error ? err.message : String(err),
          }),
      },
    )
  }

  return (
    <div className="flex flex-col">
      {keyMissing && <NoKeyNotice />}

      <Transcript
        turns={turns}
        onOpenSources={openSources}
        onViewTrace={viewTrace}
        onEvaluate={evaluate}
      />
      <div ref={endRef} />

      <Composer
        input={input}
        setInput={setInput}
        collection={collection}
        setCollection={setCollection}
        topK={topK}
        setTopK={setTopK}
        onSend={send}
        busy={busy}
        disabled={keyMissing}
      />

      {panel && (
        <SourcePanel
          context={panel.context}
          activeIndex={panel.index}
          onClose={() => setPanel(null)}
        />
      )}
    </div>
  )
}

/* --------------------------------------------------------------- transcript -- */

interface TranscriptProps {
  turns: ChatTurn[]
  onOpenSources: (turn: AssistantTurn, citationIndex: number | null) => void
  onViewTrace: (turn: AssistantTurn) => void
  onEvaluate: (turn: AssistantTurn) => void
}

function Transcript({ turns, onOpenSources, onViewTrace, onEvaluate }: TranscriptProps) {
  if (turns.length === 0) {
    return (
      <div className="font-mono text-faint text-[13px] text-center py-[72px] border border-dashed border-line rounded-[var(--radius)] mb-[14px]">
        ▢ ask a question — OpiKo retrieves context, then{' '}
        <b className="text-signal">generates a cited answer</b> in your browser
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-5 mb-[14px] pt-1">
      {turns.map((turn) => (
        <MessageBubble
          key={turn.id}
          turn={turn}
          onOpenSources={onOpenSources}
          onViewTrace={onViewTrace}
          onEvaluate={onEvaluate}
        />
      ))}
    </div>
  )
}

/* ----------------------------------------------------------------- composer -- */

interface ComposerProps {
  input: string
  setInput: (v: string) => void
  collection: string
  setCollection: (v: string) => void
  topK: number
  setTopK: (v: number) => void
  onSend: () => void
  busy: boolean
  disabled: boolean
}

function Composer(p: ComposerProps) {
  return (
    <Card className="bg-[linear-gradient(180deg,var(--panel2),var(--panel))] sticky bottom-4">
      <CardHeader>
        <CardTitle>chat · console</CardTitle>
        <span className="ml-auto font-mono text-[11px] text-faint">
          retrieve ⟶ generate ⟶ cite
        </span>
      </CardHeader>

      <div className="px-[18px] py-4">
        <label className="flex items-end gap-[11px] bg-bg2 border border-line rounded-[10px] px-[14px] focus-within:border-signal-dim focus-within:shadow-[0_0_0_3px_rgba(198,242,78,0.08)] transition-[border-color,box-shadow] duration-150">
          <span className="text-signal font-mono text-sm py-[14px]">⌖</span>
          <textarea
            value={p.input}
            onChange={(e) => p.setInput(e.target.value)}
            onKeyDown={(e) => {
              // Enter sends; Shift+Enter inserts a newline.
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                p.onSend()
              }
            }}
            rows={1}
            placeholder={p.disabled ? 'set an LLM key in settings to chat…' : 'ask a question…'}
            disabled={p.disabled}
            spellCheck={false}
            className="flex-1 bg-transparent border-0 outline-none text-ink font-mono text-[14.5px] py-[14px] tracking-[0.2px] placeholder:text-faint resize-none max-h-[160px] disabled:opacity-50"
          />
        </label>
      </div>

      <div className="flex gap-2 items-center px-[18px] pb-4 flex-wrap">
        <FieldChip label="collection">
          <input
            value={p.collection}
            onChange={(e) => p.setCollection(e.target.value)}
            spellCheck={false}
            className="bg-transparent border-0 outline-none text-ink font-semibold font-mono w-[72px]"
          />
        </FieldChip>
        <FieldChip label="top_k">
          <input
            type="number"
            min={1}
            max={50}
            value={p.topK}
            onChange={(e) => p.setTopK(clampInt(e.target.value, 1, 50, 5))}
            className="bg-transparent border-0 outline-none text-ink font-semibold font-mono w-[40px] [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none"
          />
        </FieldChip>

        <Button
          className="ml-auto"
          onClick={p.onSend}
          disabled={p.busy || p.disabled || !p.input.trim()}
        >
          {p.busy ? '◴ thinking…' : '▸ send'}
        </Button>
      </div>
    </Card>
  )
}

/** A mono control chip with a label and an inline editable value (`.chip`). */
function FieldChip({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <span className="font-mono text-[11px] text-dim bg-bg2 border border-line rounded-[8px] px-[11px] py-2 flex gap-2 items-center focus-within:border-signal-dim">
      {label}
      {children}
    </span>
  )
}

/* -------------------------------------------------------------- no-key notice -- */

function NoKeyNotice() {
  return (
    <div
      className={cn(
        'font-mono text-[12px] text-amber border border-amber/30 rounded-[10px]',
        'bg-amber/[0.05] px-[14px] py-3 mb-[14px] flex items-center gap-2 flex-wrap',
      )}
    >
      <span>⚠ no LLM key configured — generation runs in your browser.</span>
      <Link to="/settings" className="text-signal underline underline-offset-2 hover:opacity-80">
        configure in settings →
      </Link>
    </div>
  )
}

/* ------------------------------------------------------------------ helpers -- */

/** Collapse the conversation into prior model history (drops in-flight/errored). */
function toHistory(turns: ChatTurn[]): ChatMessage[] {
  const out: ChatMessage[] = []
  for (const t of turns) {
    if (t.role === 'user') {
      out.push({ role: 'user', content: t.content })
    } else if (t.status === 'done' && t.content.trim()) {
      out.push({ role: 'assistant', content: t.content })
    }
  }
  return out
}

let counter = 0
/** Monotonic id for turns — avoids key collisions on rapid sends. */
function uid(): string {
  counter += 1
  return `t${Date.now().toString(36)}-${counter}`
}

function clampInt(raw: string, min: number, max: number, fallback: number): number {
  const n = Number.parseInt(raw, 10)
  if (Number.isNaN(n)) return fallback
  return Math.min(max, Math.max(min, n))
}
