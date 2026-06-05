import { streamOpenAI } from './openai'
import { streamOllama } from './ollama'
import type { ChatMessage, LLMConfig } from './types'

export type { ChatMessage, LLMConfig } from './types'

/**
 * Stream a chat completion from the configured provider, yielding content
 * tokens as they arrive. Dispatches on `config.provider`; the Chat page (a
 * later task) consumes this directly for incremental rendering.
 */
export function streamChat(
  config: LLMConfig,
  messages: ChatMessage[],
): AsyncGenerator<string> {
  switch (config.provider) {
    case 'openai':
      return streamOpenAI(config, messages)
    case 'ollama':
      return streamOllama(config, messages)
    default: {
      // Exhaustiveness guard — a new provider must be wired above.
      const never: never = config.provider
      throw new Error(`unsupported LLM provider: ${String(never)}`)
    }
  }
}

/**
 * Non-streaming convenience: drain `streamChat` into a single string.
 *
 * Used by the Settings "Test connection" button, which only needs the final
 * answer (not incremental tokens) to confirm the provider call round-trips.
 */
export async function complete(
  config: LLMConfig,
  messages: ChatMessage[],
): Promise<string> {
  let out = ''
  for await (const token of streamChat(config, messages)) {
    out += token
  }
  return out
}
