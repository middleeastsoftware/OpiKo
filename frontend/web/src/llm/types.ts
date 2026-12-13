/**
 * Client-side LLM contracts.
 *
 * Generation in OpiKo happens in the browser — the user supplies their own
 * provider key, which lives only in localStorage and is never sent to the
 * OpiKo backend. These types are the shared shape for every provider adapter.
 */

/** One turn in a chat completion request. */
export interface ChatMessage {
  role: 'system' | 'user' | 'assistant'
  content: string
}

/** Resolved generation config (from the persisted `llm` store). */
export interface LLMConfig {
  provider: 'openai' | 'ollama'
  /** Bearer key for OpenAI; ignored (and may be empty) for Ollama. */
  apiKey: string
  model: string
  /** Override the provider base URL (used by Ollama; default localhost:11434). */
  baseUrl?: string
}
