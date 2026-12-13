# Knowledge Graph — RAG Integration: Overview

This document series defines the full integration of the Knowledge Graph into Opiko's existing RAG pipeline.
Apply each file in order from `01_settings.md` through `12_collection_settings.md`.
Do not begin the next step until the current one is complete and verified.

---

## Non-Negotiable Architectural Decisions

### Core Principles
- Opiko's existing pipeline architecture is **not modified** — only extended
- No additional embedding model is introduced — Opiko's **own embedder** is used throughout
- LLM generation uses Opiko's **LiteLLM client** via `complete_messages(messages)` — not `complete(prompt)`
- The Knowledge Graph project's extraction prompts and ingestion pipeline are **untouched**
- GraphEnricher talks **directly to Neo4j** — it does not call the Knowledge Graph REST API

### Ingest Integration Method
- A **hook mechanism** is added to `IngestPipeline` — no ingest endpoint is modified directly
- After a document is successfully ingested by Opiko, the hook calls the Knowledge Graph API (`POST /ingest`) to trigger entity and relation extraction in the KG project
- Hook failures **never block** the main pipeline — they are logged and swallowed
- Retry (`POST /ingest/jobs/{id}/retry`) and file watcher both use the same pipeline, so the hook fires automatically for them too

### Entity Linking
- **GLiNER Multilingual V1** (`urchade/gliner_multi-v2.1`) is used — local, open-source
- GLiNER performs both entity detection and type classification in a single pass
- MongoDB's existing `entities` field (KeyBERT keywords) is **not used** — GLiNER re-processes chunk content directly
- The label list is derived from Neo4j node types; updating the schema only requires updating the label list — no retraining

---

## The 4 GraphEnricher Modes

```
User sends a query
       │
       ├─ PARALLEL_HYBRID   → Query enrichment + Chunk enrichment run concurrently (asyncio.gather)
       ├─ CHUNK_ENRICHMENT  → Only chunk content is processed through GLiNER → Neo4j
       ├─ QUERY_FALLBACK    → Query enrichment first; if Neo4j returns zero relations, fall back to chunk
       └─ QUERY_ENRICHMENT  → Only the user query is processed through GLiNER → Neo4j
       │
       ▼
  GraphEnricher(mode)
       │
       ▼
Opiko RAG chunks + Graph Context → LLM
```

### Critical Rule: Fallback Trigger
In `QUERY_FALLBACK` mode, the fallback is triggered when **Neo4j returns zero relations** —
not when GLiNER finds zero entities. "Entity found" ≠ "sufficient context retrieved".
This distinction must be preserved in code.

---

## Hop Depth per Mode (Fixed)

| Mode | Query Hops | Chunk Hops |
|---|---|---|
| QUERY_ENRICHMENT | 2 | — |
| CHUNK_ENRICHMENT | — | 1 |
| PARALLEL_HYBRID | 2 | 1 |
| QUERY_FALLBACK | 2 (first attempt) | 1 (fallback only) |

Chunk enrichment uses 1 hop because a Neo4j query is issued per chunk;
deeper traversal multiplies latency linearly with chunk count.

---

## Output Structure

Two levels of graph context are carried through the pipeline:

| Field | Carried On | Populated In |
|---|---|---|
| `query_graph_context` | `SearchResultResponse`, `ChatResponse` | QUERY_ENRICHMENT, PARALLEL_HYBRID, QUERY_FALLBACK (when query succeeds) |
| `graph_context` | Each `SearchResultItem` | CHUNK_ENRICHMENT, PARALLEL_HYBRID |

---

## LLM Prompt Message Order

```
[SYSTEM]           ← Static system instruction
[Graph Context]    ← query_graph_context as a user message (only when non-empty)
[Assistant Ack]    ← "I understand the graph context..." (assistant turn)
[History]          ← Last 10 conversation turns
[Chunks]           ← Chunk content + per-chunk graph_context when available
[Assistant Ack]    ← "I have reviewed all context..." (assistant turn)
[User Query]       ← Final user message
```

---

## APIs to Integrate

| API | Integration Type | Description |
|---|---|---|
| `POST /ingest/run` | Hook | KG hook fires after successful ingest |
| `POST /ingest/content` | Hook | KG hook fires after successful ingest |
| `POST /ingest/upload` | Hook | KG hook fires after successful ingest |
| `POST /ingest/upload-batch` | Hook | KG hook fires for each file |
| `POST /ingest/jobs/{id}/retry` | Automatic | Same pipeline — hook fires automatically |
| `POST /ingest/watch` | Automatic | Watcher uses same pipeline — hook fires automatically |
| `POST /retrieve/search` | GraphEnricher | Graph context added after search, before refine |
| `POST /retrieve/chat` | New endpoint | Vector search + graph enrichment + LLM generation |
| `GET /health` | Health check | Neo4j connectivity check added |
| `OpiKoSettings` | Config | Neo4j and GraphEnricher settings added |
| `PUT /settings/overrides` | Runtime setting | GraphEnricher default mode can be changed at runtime |
| `PUT /collections/{name}/settings` | Per-collection | Per-collection mode override |
| `POST /evaluate/run` | Enrichment | Graph context included in RAGAS evaluation |
| `src/opiko/api/schemas.py` | Models | Graph context fields added to response models |

---

## New Files to Create

```
src/opiko/graph/
    __init__.py       ← Module marker
    models.py         ← GraphMode enum, GraphEnricherOutput, GraphRelation
    gliner.py         ← GLiNER entity linker
    client.py         ← Async Neo4j client
    enricher.py       ← GraphEnricher with 4 strategies
    hook.py           ← IngestPipeline post-ingest hook
    prompt.py         ← LLM message assembler

src/opiko/api/routers/
    chat.py           ← POST /retrieve/chat
```

---

## Application Order

| File | Contents |
|---|---|
| `01_settings.md` | Neo4j config, GraphEnricher settings, ConnectionManager update |
| `02_gliner.md` | GLiNER module and domain models |
| `03_graph_client.md` | Async Neo4j client |
| `04_graph_enricher.md` | GraphEnricher — all 4 strategies |
| `05_ingest_hook.md` | IngestPipeline hook mechanism |
| `06_retrieve_search.md` | `/retrieve/search` — GraphEnricher wiring |
| `07_retrieve_chat.md` | New `/retrieve/chat` endpoint |
| `08_prompt_assembly.md` | LLM message assembler |
| `09_health.md` | Neo4j health check |
| `10_evaluate.md` | Evaluate — include graph context in RAGAS |
| `11_schemas.md` | Add graph fields to response models |
| `12_collection_settings.md` | Per-collection GraphEnricher mode |
