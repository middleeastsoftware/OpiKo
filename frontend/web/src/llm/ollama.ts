import type { ChatMessage, LLMConfig } from './types'

const DEFAULT_OLLAMA_BASE = 'http://localhost:11434'

interface OllamaChunk {
  message?: { content?: string }
  error?: string
  done?: boolean
}

/**
 * Stream a chat completion from a local Ollama server, yielding content tokens.
 *
 * Ollama is key-free and local, so no auth header is needed. Its `/api/chat`
 * endpoint returns newline-delimited JSON (NDJSON): one JSON object per line,
 * each carrying `message.content`. We buffer partial lines across reads.
 */
export async function* streamOllama(
  config: LLMConfig,
  messages: ChatMessage[],
): AsyncGenerator<string> {
  const base = (config.baseUrl?.trim() || DEFAULT_OLLAMA_BASE).replace(/\/+$/, '')

  const response = await fetch(`${base}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      model: config.model,
      messages,
      stream: true,
    }),
  })

  if (!response.ok || !response.body) {
    throw new Error(`Ollama request failed (${response.status} ${response.statusText})`)
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })

      const lines = buffer.split('\n')
      buffer = lines.pop() ?? ''

      for (const line of lines) {
        const token = parseLine(line)
        if (token) yield token
      }
    }

    const tail = parseLine(buffer)
    if (tail) yield tail
  } finally {
    reader.releaseLock()
  }
}

/** Parse one NDJSON line into its content token; surface server-side errors. */
function parseLine(line: string): string {
  const trimmed = line.trim()
  if (!trimmed) return ''
  try {
    const json = JSON.parse(trimmed) as OllamaChunk
    if (json.error) throw new Error(`Ollama: ${json.error}`)
    return json.message?.content ?? ''
  } catch (err) {
    // A real Ollama error object must propagate; a partial-JSON fragment shouldn't.
    if (err instanceof Error && err.message.startsWith('Ollama:')) throw err
    return ''
  }
}
