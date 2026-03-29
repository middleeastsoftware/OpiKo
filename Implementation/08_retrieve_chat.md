# 07 — Retrieve Chat: New `/retrieve/chat` Endpoint

Create `src/opiko/api/routers/chat.py` and register it in `app.py`.
This endpoint combines Opiko's vector search, graph enrichment, and LLM generation into a single call.
Prompt quality is controlled by Opiko — not delegated to the client.

---

## Pipeline Flow

```
POST /retrieve/chat
  1. Vector search via SearchEngine
  2. Refine (filter + rerank) via RefinePipeline
  3. Graph enrichment via GraphEnricher
  4. Assemble LLM messages via build_llm_messages (prompt.py)
  5. LLM generation via LiteLLMClient.complete_messages(messages)
  6. Return ChatResponse
```

---

## 1. `src/opiko/api/routers/chat.py`

### Request model: `ChatRequest`

| Field | Type | Default | Constraints | Description |
|---|---|---|---|---|
| `query` | `str` | — | `min_length=1` | User's question |
| `collection` | `str \| None` | `None` | — | Collection to search |
| `top_k` | `int \| None` | `None` | `ge=1, le=50` | Max chunks to retrieve |
| `score_threshold` | `float \| None` | `None` | `ge=0.0, le=1.0` | Minimum similarity score |
| `graph_mode` | `str \| None` | `None` | — | Override enrichment mode |
| `conversation_history` | `list[dict]` | `[]` | — | Previous turns for multi-turn chat |
| `filters` | `dict \| None` | `None` | — | Search filters |

### Response model: `ChatResponse`

| Field | Type | Description |
|---|---|---|
| `query_id` | `uuid.UUID` | Unique ID for this request |
| `answer` | `str` | LLM-generated answer |
| `chunks_used` | `list[SearchResultItem]` | Refined chunks (with `graph_context` when available) |
| `query_graph_context` | `str \| None` | Query-level graph context |
| `entities_found` | `int` | Total graph entities matched |
| `relations_found` | `int` | Total graph relations retrieved |
| `latency_ms` | `float` | End-to-end latency |

### `POST /chat` endpoint logic

**Dependencies:** `EngineDep`, `RefineDep`, `GraphEnricherDep`, `SettingsDep`, `SettingsResolverDep`, `ResolverDep`, `ConnDep`

**Steps:**

**Step 1 — Vector search:**
Build a `SearchQuery` from the request fields and call `await engine.search(query)`.
Raise `HTTP 503` if search raises. Raise `HTTP 404` if `response.results` is empty.

**Step 2 — Refine:**
Call `await refine_pipeline.refine(query_text=body.query, chunks=response.results)`.
On failure, log a warning and fall back to the raw search results.

**Step 3 — Graph enrichment:**
If `graph_enricher` is not `None` and there are results:
- Resolve mode: `GraphMode(body.graph_mode) if body.graph_mode else None`
- Call `await graph_enricher.enrich(query=body.query, results=refined_chunks, mode=mode)`
- On failure, log a warning and continue with `graph_output = None`

**Step 4 — Build result items:**
For each `RankedChunk` in `refine_result.ranked_chunks`, build a `SearchResultItem`.
Score = `rerank_score if rerank_score is not None else original_score`.
Attach `graph_context` from `graph_output.chunk_graph_contexts.get(str(chunk.chunk_id))` if available.

**Step 5 — Build LLM messages:**
Call `build_llm_messages` from `opiko.graph.prompt`:

```python
messages = build_llm_messages(
    query=body.query,
    chunks=chunk_items,
    query_graph_context=graph_output.query_graph_context if graph_output else None,
    conversation_history=body.conversation_history,
)
```

**Step 6 — LLM generation:**
Build a `LiteLLMClient` via `get_llm_client`:

```python
from opiko.generate.llm.factory import get_llm_client

llm_client = await get_llm_client(
    model=settings_resolver.graph_chat_model,
    settings=settings,
    temperature=0.5,
    max_tokens=2048,
    resolver=resolver,
)
answer = await llm_client.complete_messages(messages)
```

Use `complete_messages(messages)` — **not** `complete(prompt)`.
Raise `HTTP 503` on failure.

**Step 7 — Return `ChatResponse`.**

---

## 2. Register in `src/opiko/api/app.py`

### 2a. Import

```python
from opiko.api.routers import chat
```

### 2b. Register router

```python
app.include_router(chat.router, prefix="/retrieve", tags=["retrieve"])
```

This makes the endpoint available at `POST /retrieve/chat`, consistent with `POST /retrieve/search`.

---

## Checklist

- [ ] `src/opiko/api/routers/chat.py` created
- [ ] `ChatRequest` and `ChatResponse` models defined
- [ ] Vector search raises `HTTP 503` on error, `HTTP 404` when no results
- [ ] Refine failure falls back to raw results — never raises
- [ ] Graph enrichment failure is caught — chat continues without graph context
- [ ] LLM generation uses `complete_messages(messages)` — not `complete(prompt)`
- [ ] LLM model comes from `settings_resolver.graph_chat_model`
- [ ] LLM failure raises `HTTP 503`
- [ ] `chat.router` registered under `prefix="/retrieve"` in `app.py`
- [ ] Endpoint is available at `POST /retrieve/chat`
