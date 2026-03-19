# OpiKo — Retrieve Module + API Layer Scope Document

## Overview

This document defines the scope for:
1. **retrieve** module (Module 4 of 7) — vector search, metadata filtering, result hydration
2. **API layer** — FastAPI REST API serving both ingest and retrieve (and future modules)

---

## 1. Retrieve Module

### 1.1 Contract

```
Query (text) → retrieve → list[Result] (chunks with scores, content, enrichments)
```

### 1.2 Search Capabilities

| Feature | Implementation | Status |
|---------|---------------|--------|
| Vector search | Qdrant similarity (cosine) via existing `QdrantVectorStore` | Launch |
| Metadata filtering | PG columns + Mongo metadata fields as filters | Launch |
| Hybrid search (sparse+dense) | Qdrant built-in | Deferred |
| Keyword/BM25 | Not needed for now | Deferred |

### 1.3 Search Flow

```
Query text
    → Embed query (via BaseEmbedder, configurable — may differ from index model)
    → Qdrant vector search (top_k, score threshold, metadata filters)
    → Hydrate results:
        ├── PG: fetch chunk content + document metadata
        └── Mongo: fetch enrichments (summary, entities, keywords)
    → Return list[Result]
```

### 1.4 Configuration

```python
# New settings added to OpiKoSettings
retrieve_top_k: int = 5                              # default results count
retrieve_score_threshold: float = 0.3                 # minimum similarity score, 0 = disabled
retrieve_collection: str | None = None                # specific collection, None = active model
retrieve_embedding_provider: str | None = None        # None = same as ingest
retrieve_embedding_model: str | None = None           # None = same as ingest
```

Environment variables:
```
OPIKO_RETRIEVE_TOP_K=5
OPIKO_RETRIEVE_SCORE_THRESHOLD=0.3
OPIKO_RETRIEVE_COLLECTION=                    # empty = active model collection
OPIKO_RETRIEVE_EMBEDDING_PROVIDER=            # empty = same as ingest
OPIKO_RETRIEVE_EMBEDDING_MODEL=               # empty = same as ingest
```

### 1.5 Models

`src/opiko/retrieve/models.py`:

```python
class SearchQuery:
    """Input to the retrieve module."""
    id: UUID
    text: str
    top_k: int = 5
    score_threshold: float = 0.3
    collection: str | None = None
    filters: SearchFilters | None = None
    timestamp: datetime

class SearchFilters:
    """Flexible filtering across PG + Mongo."""
    source: str | None = None
    file_type: str | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    custom_tags: list[str] | None = None
    metadata: dict | None = None          # arbitrary Mongo metadata fields

class ScoredChunk:
    """A chunk with its similarity score."""
    chunk_id: UUID
    document_id: UUID
    content: str
    score: float
    chunk_index: int
    section_title: str | None
    page_number: int | None
    source: str
    file_type: str

class EnrichedResult:
    """Fully hydrated search result — chunk + document + enrichments."""
    chunk: ScoredChunk
    document_source: str
    document_file_type: str
    summary: str | None = None
    entities: list[str] | None = None
    keywords: list[str] | None = None
    enrichment_metadata: dict | None = None

class SearchResponse:
    """Complete search response."""
    query_id: UUID
    query_text: str
    strategy: str                          # "vector", "hybrid" (future)
    results: list[EnrichedResult]
    total_found: int
    latency_ms: float
    collection_searched: str
```

### 1.6 Search Result Logging (PG)

New table for evaluator feedback loop:

#### Table: `search_logs`

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID | PK |
| `query_id` | UUID | References SearchQuery.id |
| `query_text` | TEXT | Original query |
| `strategy` | VARCHAR(50) | vector, hybrid |
| `collection` | VARCHAR(200) | Collection searched |
| `top_k` | INTEGER | Requested |
| `score_threshold` | FLOAT | Applied threshold |
| `results_count` | INTEGER | Actual results returned |
| `result_chunk_ids` | UUID[] | Array of returned chunk IDs |
| `result_scores` | FLOAT[] | Corresponding scores |
| `latency_ms` | FLOAT | Total search latency |
| `filters_applied` | JSONB | Filters used |
| `created_at` | TIMESTAMPTZ | |

Index: `created_at`, `query_id`

### 1.7 Multi-Collection Search

- Default: search active embedding model collection (`opiko_{model_name}`)
- Configurable: specify collection name via `SearchQuery.collection` or config
- Collection name resolved at runtime from `OPIKO_RETRIEVE_COLLECTION` or active model

### 1.8 Result Hydration

After Qdrant returns `chunk_id + score`:

1. **PG batch fetch**: `SELECT * FROM chunks WHERE id IN (...)` joined with `documents` — gets content, source, file_type, section_title, page_number
2. **Mongo batch fetch**: `chunk_enrichments.find({"chunk_id": {"$in": [...]}})` — gets summary, entities, keywords
3. **Merge**: combine into `EnrichedResult` list, preserve Qdrant score ordering

All fetches are async and concurrent (PG + Mongo in parallel).

### 1.9 Query Embedding

- Reuses `BaseEmbedder` interface from `opiko.ingest.embeddings`
- Configurable: retrieve can use a different model than ingest (e.g., query-optimized model)
- Default: same provider + model as ingest
- Factory: `get_query_embedder()` in `opiko/retrieve/embeddings.py` — resolves from config, falls back to ingest settings

### 1.10 Project Layout Addition

```
src/opiko/retrieve/
├── __init__.py
├── models.py              # SearchQuery, SearchFilters, ScoredChunk, EnrichedResult, SearchResponse
├── engine.py              # SearchEngine — main orchestrator
├── embeddings.py          # get_query_embedder() — resolves query embedding config
├── hydrator.py            # ResultHydrator — PG + Mongo parallel fetch
├── filters.py             # FilterBuilder — converts SearchFilters to Qdrant/PG filters
├── logger.py              # SearchLogger — writes to search_logs PG table
└── repository.py          # PgSearchLogRepo — search log CRUD
```

### 1.11 CLI Commands

```
opiko retrieve search "my query" [--top-k 5] [--threshold 0.3] [--collection NAME] [--filter-source PATH] [--filter-type pdf]
opiko retrieve history [--limit 20]             # show recent search logs
```

### 1.12 Observability

OTel spans:
```
retrieve.search
├── retrieve.embed_query
├── retrieve.vector_search
├── retrieve.hydrate
│   ├── retrieve.hydrate.pg_fetch
│   └── retrieve.hydrate.mongo_fetch
└── retrieve.log_search
```

---

## 2. API Layer

### 2.1 Framework & Architecture

| Decision | Choice |
|----------|--------|
| Framework | **FastAPI** (async) |
| Architecture | **Monolith** — single app, module-based routers |
| Protocol | **REST only** |
| Server | **uvicorn** |
| Auth | None for now (add later) |
| Rate limiting | None for now |
| Response models | Pydantic domain models (shared with internal) |

### 2.2 API Structure

```
src/opiko/api/
├── __init__.py
├── app.py                 # FastAPI app factory, lifespan (startup/shutdown)
├── deps.py                # Dependency injection (ConnectionManager, settings, embedder)
├── routers/
│   ├── __init__.py
│   ├── health.py          # GET /health
│   ├── ingest.py          # POST /ingest/run, GET /ingest/jobs, POST /ingest/retry, etc.
│   └── retrieve.py        # POST /retrieve/search, GET /retrieve/history
└── schemas.py             # Request/response wrappers (pagination, errors) if needed
```

### 2.3 Endpoints

#### Health

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/health` | Health check (PG + Mongo + Qdrant status + latency) |

#### Ingest

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/ingest/run` | Start ingest job (body: source, profile) |
| `GET` | `/ingest/jobs` | List recent jobs (pagination) |
| `GET` | `/ingest/jobs/{job_id}` | Job detail with per-document status |
| `POST` | `/ingest/jobs/{job_id}/retry` | Retry failed documents |
| `POST` | `/ingest/embed` | Trigger embedding background job |
| `POST` | `/ingest/enrich` | Trigger enrichment (body: type, force) |
| `POST` | `/ingest/reset` | Clear all data (requires confirmation body) |
| `GET` | `/ingest/documents` | List documents (pagination, filters) |
| `GET` | `/ingest/documents/{doc_id}` | Document detail with chunks |

#### Retrieve

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/retrieve/search` | Search chunks (body: query, top_k, threshold, filters) |
| `GET` | `/retrieve/history` | Recent search logs (pagination) |
| `GET` | `/retrieve/history/{query_id}` | Search log detail |

### 2.4 App Lifespan

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    conn_manager = ConnectionManager(settings)
    await conn_manager.startup()
    app.state.connections = conn_manager
    yield
    # Shutdown
    await conn_manager.shutdown()
```

### 2.5 CLI Integration

CLI and API share the same service layer. CLI calls services directly, API calls them through FastAPI routes:

```
CLI (Click)  ──→  Service Layer (IngestPipeline, SearchEngine)  ←── API (FastAPI)
                           ↓
                    Repositories / Stores
```

### 2.6 Running

```bash
# API server
uv run uvicorn opiko.api.app:create_app --factory --host 0.0.0.0 --port 8000 --reload

# Or via CLI
opiko serve [--host 0.0.0.0] [--port 8000] [--reload]

# Or via Makefile
make serve
```

### 2.7 Docker Update

Add to docker-compose.yml:
```yaml
opiko-api:
  build: .
  command: uvicorn opiko.api.app:create_app --factory --host 0.0.0.0 --port 8000
  ports:
    - "8000:8000"
  depends_on:
    postgres:
      condition: service_healthy
    mongodb:
      condition: service_started
    qdrant:
      condition: service_started
  env_file: .env
```

### 2.8 OpenAPI Docs

FastAPI auto-generates:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`
- OpenAPI JSON: `http://localhost:8000/openapi.json`

---

## 3. Key Dependencies (New)

| Package | Purpose |
|---------|---------|
| `fastapi` | API framework |
| `uvicorn[standard]` | ASGI server |

---

## 4. Acceptance Criteria

### Retrieve
- [ ] Vector search returns ranked chunks from Qdrant
- [ ] Metadata filtering works (source, file_type, date range, custom tags, arbitrary Mongo fields)
- [ ] Query embedding uses configurable provider (default: same as ingest)
- [ ] Results hydrated from all 3 stores (Qdrant score + PG content + Mongo enrichments)
- [ ] Score threshold filters low-relevance results
- [ ] Multi-collection search works (specify collection or use default)
- [ ] Search logs persisted in PG `search_logs` table
- [ ] CLI `opiko retrieve search "query"` works
- [ ] OTel spans for all retrieve stages
- [ ] Alembic migration for `search_logs` table

### API Layer
- [ ] FastAPI app boots with `uvicorn`
- [ ] `GET /health` returns store status
- [ ] All ingest endpoints work (run, jobs, retry, embed, enrich, reset, documents)
- [ ] `POST /retrieve/search` returns hydrated results
- [ ] `GET /retrieve/history` returns search logs
- [ ] OpenAPI docs accessible at `/docs`
- [ ] CLI `opiko serve` starts the API server
- [ ] Docker Compose includes opiko-api service
- [ ] Existing CLI commands continue to work alongside API

---

## 5. Out of Scope

- Authentication / authorization (deferred)
- Rate limiting (deferred)
- Hybrid search / BM25 (deferred)
- WebSocket / SSE streaming (deferred)
- Pre-retrieve query transformation (separate module)
- Refine / reranking (separate module)
- Generate / LLM response (separate module)
