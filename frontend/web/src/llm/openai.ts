import type { ChatMessage, LLMConfig } from './types'

const OPENAI_URL = 'https://api.openai.com/v1/chat/completions'

interface OpenAIDelta {
  choices?: Array<{ delta?: { content?: string | null } }>
}

/**
 * Stream a chat completion from the OpenAI API, yielding content tokens.
 *
 * OpenAI supports CORS for browser-side calls, so we POST directly from the SPA
 * with the user's key in an `Authorization: Bearer` header. The response is a
 * Server-Sent Events stream: `data: {json}` lines terminated by `data: [DONE]`.
 * We decode the byte stream, split on event boundaries, and extract
 * `choices[0].delta.content` from each chunk.
 */
export async function* streamOpenAI(
  config: LLMConfig,
  messages: ChatMessage[],
): AsyncGenerator<string> {
  const response = await fetch(OPENAI_URL, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${config.apiKey}`,
    },
    body: JSON.stringify({
      model: config.model,
      messages,
      stream: true,
    }),
  })

  if (!response.ok || !response.body) {
    throw new Error(await readOpenAIError(response))
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  // Carry incomplete trailing bytes/lines between reads.
  let buffer = ''

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })

      // SSE events are separated by a blank line; lines by \n. We process all
      // complete lines and keep the (possibly partial) last fragment buffered.
      const lines = buffer.split('\n')
      buffer = lines.pop() ?? ''

      for (const raw of lines) {
        const line = raw.trim()
        if (!line || !line.startsWith('data:')) continue

        const payload = line.slice(5).trim()
        if (payload === '[DONE]') return

        const token = extractToken(payload)
        if (token) yield token
      }
    }

    // Flush any trailing buffered line after the stream closes.
    const tail = buffer.trim()
    if (tail.startsWith('data:')) {
      const payload = tail.slice(5).trim()
      if (payload !== '[DONE]') {
        const token = extractToken(payload)
        if (token) yield token
      }
    }
  } finally {
    reader.releaseLock()
  }
}

/** Parse a single SSE data payload into its content delta, ignoring junk. */
function extractToken(payload: string): string {
  try {
    const json = JSON.parse(payload) as OpenAIDelta
    return json.choices?.[0]?.delta?.content ?? ''
  } catch {
    // A malformed/partial JSON fragment — skip it rather than crash the stream.
    return ''
  }
}

/** Build a readable error from a non-2xx OpenAI response body. */
async function readOpenAIError(response: Response): Promise<string> {
  let detail = ''
  try {
    const body = (await response.json()) as { error?: { message?: string } }
    detail = body.error?.message ?? ''
  } catch {
    // Body wasn't JSON — fall through to the status line.
  }
  return detail
    ? `OpenAI ${response.status}: ${detail}`
    : `OpenAI request failed (${response.status} ${response.statusText})`
}
