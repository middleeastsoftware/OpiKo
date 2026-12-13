# 08 — Prompt Assembly: LLM Message Builder

Create `src/opiko/graph/prompt.py`. This module builds the LLM message list
and formats graph context as human-readable text.
Prompt quality is owned by Opiko — not the client.

---

## Design Notes

- The system prompt instructs the LLM to use both document excerpts and graph relationships
- Query-level graph context is injected as a `user` + `assistant` turn pair before the chunks, so the LLM treats it as established background knowledge
- Chunk-level graph context is appended inline within each chunk's text block
- `max_context_chars` prevents the prompt from exceeding the LLM's context window; chunks are omitted from the end when the limit is reached
- Conversation history is capped at the last 10 messages
- The file exports two public functions: `build_context_string` and `build_llm_messages`

---

## 1. System Prompt

Define a module-level constant `SYSTEM_PROMPT`. It should:
- State the assistant's role: answering using both document excerpts and a knowledge graph
- Instruct it to use graph relationships to explain entity connections
- Forbid inventing entities or relations not present in the provided context
- Ask it to note gaps when context is incomplete
- Ask it to cite sources using `[source: filename]` format

---

## 2. `build_context_string(entities, relations) -> str`

**Purpose:** Format raw Neo4j data into a readable text block.

**Parameters:**
- `entities: list[dict]` — from `GraphClient.get_context_for_entities`
- `relations: list[GraphRelation]` — from `GraphClient.get_context_for_entities`

**Output format:**

```
Entities:
- EntityName (NodeType): description [source: doc.pdf]

Relations:
EntityA RELATION_TYPE EntityB (description) [evidence: "..."]
```

Rules:
- Include `(NodeType)` when `label` is present
- Include `: description` when `description` is non-empty
- Include `[source: source_doc]` when `source_doc` is non-empty
- For relations: include `(description)` when present; include `[evidence: "..."]` when present, truncated to 200 chars
- Return an empty string if both lists are empty

---

## 3. `build_llm_messages(query, chunks, query_graph_context, conversation_history, max_context_chars) -> list[dict]`

**Purpose:** Build the full OpenAI-style message list for LLM generation.

**Parameters:**
- `query: str` — the user's question
- `chunks: list` — `SearchResultItem` objects (have `.content`, `.source`, `.section_title`, `.page_number`, `.graph_context`)
- `query_graph_context: str | None` — query-level graph context
- `conversation_history: list[dict] | None` — previous turns
- `max_context_chars: int` — defaults to `12000`

**Message construction order:**

| Turn | Role | Content | Condition |
|---|---|---|---|
| 1 | `system` | `SYSTEM_PROMPT` | Always |
| 2 | `user` | `"Knowledge graph context:\n{query_graph_context}"` | Only when `query_graph_context` is non-empty |
| 3 | `assistant` | Short acknowledgement of the graph context | Only when turn 2 is present |
| 4–N | `user`/`assistant` | Last 10 messages from `conversation_history` | Only `role` = `user` or `assistant`, skip others |
| N+1 | `user` | Formatted chunk block | Always when chunks are non-empty |
| N+2 | `assistant` | Short acknowledgement of having reviewed the context | Always when chunks are non-empty |
| Last | `user` | `query` | Always |

**Chunk block format:**

For each chunk (stop adding when `total_chars > max_context_chars`):

```
[index+1] Source: {chunk.source}
Section: {chunk.section_title}   ← only when present
Page: {chunk.page_number}         ← only when present

{chunk.content}

Graph context:
{chunk.graph_context}             ← only when present and non-empty
```

Separate chunks with `---`. If the limit is reached before all chunks are included,
append a note: `[N more chunks omitted — context limit reached]`.

---

## Checklist

- [ ] `src/opiko/graph/prompt.py` created
- [ ] `SYSTEM_PROMPT` is a module-level constant
- [ ] `build_context_string` returns empty string for empty inputs
- [ ] `build_context_string` truncates evidence text to 200 characters
- [ ] `build_llm_messages` inserts graph context as a `user`+`assistant` pair before chunks
- [ ] `build_llm_messages` caps conversation history at 10 messages
- [ ] `build_llm_messages` respects `max_context_chars` — omits trailing chunks when exceeded
- [ ] `build_llm_messages` includes `chunk.graph_context` inline within each chunk block
- [ ] Both functions are importable from `opiko.graph.prompt`
