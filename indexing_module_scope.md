# OpiKo — Ingest Module Scope Document (v2)

## Project Overview

This document defines the complete scope for the **ingest** module (Module 1 of 7) in OpiKo, a modular RAG system. This is the v2 spec incorporating PostgreSQL, MongoDB, and Vector Store as three separate storage layers.

---

## 1. Project Setup & Infrastructure

### 1.1 Package Management & Python

| Decision | Choice |
|----------|--------|
| Package manager | **uv + pyproject.toml** |
| Python version | **3.13** |
| Project structure | **Modular monolith** under `src/opiko/` |

### 1.2 Project Layout

```
opiko/
├── pyproject.toml
├── uv.lock
├── .env / .env.example
├── CLAUDE.md
├── indexing_module_scope.md
├── Dockerfile
├── docker-compose.yml               # opiko-app + postgres + mongodb + qdrant
├── Makefile
├── README.md
├── alembic/                          # PG migrations
│   ├── alembic.ini
│   ├── env.py
│   └── versions/
├── profiles/                         # Source profiles
│   ├── default.yaml
│   ├── legal_docs.yaml
│   └── web_content.yaml
├── src/
│   └── opiko/
│       ├── __init__.py
│       ├── cli.py                    # Click CLI
│       ├── health.py                 # Health check endpoint
│       ├── shared/
│       │   ├── __init__.py
│       │   ├── config.py             # OpiKoSettings
│       │   ├── profiles.py           # Source profile loader
│       │   ├── protocols.py          # Cross-cutting protocols
│       │   ├── logging.py            # loguru config
│       │   └── telemetry.py          # OpenTelemetry setup
│       ├── ingest/                   # CURRENT FOCUS
│       │   ├── __init__.py
│       │   ├── models.py             # Pydantic models: Document, Chunk, EmbeddedChunk, etc.
│       │   ├── pipeline.py           # Streaming pipeline orchestrator
│       │   ├── queue.py              # Async queue/channel between pipeline steps
│       │   ├── coordinator.py        # Cross-store transactional coordinator
│       │   ├── loaders/
│       │   │   ├── __init__.py
│       │   │   ├── base.py           # BaseLoader
│       │   │   ├── pdf.py
│       │   │   ├── docx.py
│       │   │   ├── markdown.py
│       │   │   ├── url.py
│       │   │   ├── cloud.py          # S3/GCS
│       │   │   └── registry.py       # LoaderRegistry
│       │   ├── chunking/
│       │   │   ├── __init__.py
│       │   │   ├── base.py           # BaseChunker
│       │   │   ├── semantic.py
│       │   │   └── recursive.py
│       │   ├── embeddings/
│       │   │   ├── __init__.py
│       │   │   ├── base.py           # BaseEmbedder
│       │   │   ├── openai.py
│       │   │   ├── cohere.py
│       │   │   ├── local.py
│       │   │   └── factory.py        # get_embedder()
│       │   ├── enrichment/
│       │   │   ├── __init__.py
│       │   │   ├── base.py           # BaseEnricher
│       │   │   ├── summarizer.py     # LLM-based or local
│       │   │   ├── extractor.py      # spaCy / KeyBERT / LLM
│       │   │   └── scheduler.py      # Async enrichment job scheduler
│       │   ├── repositories/
│       │   │   ├── __init__.py
│       │   │   ├── pg_document.py    # PgDocumentRepo
│       │   │   ├── pg_chunk.py       # PgChunkRepo
│       │   │   ├── pg_job.py         # PgJobRepo
│       │   │   ├── mongo_metadata.py # MongoMetadataRepo
│       │   │   ├── mongo_enrichment.py # MongoEnrichmentRepo
│       │   │   └── vector_store.py   # VectorChunkRepo
│       │   ├── db/
│       │   │   ├── __init__.py
│       │   │   ├── pg_models.py      # SQLAlchemy table models
│       │   │   ├── pg_session.py     # Async session factory + pool
│       │   │   ├── mongo_client.py   # Motor client + pool
│       │   │   └── connections.py    # Connection manager (all 3 pools)
│       │   ├── jobs/
│       │   │   ├── __init__.py
│       │   │   ├── embed_job.py      # Background embedding job
│       │   │   └── enrich_job.py     # Background enrichment job
│       │   └── tracker.py            # Incremental indexing (uses PG now)
│       ├── route/                     # empty placeholder
│       │   └── __init__.py
│       ├── pre_retrieve/              # empty placeholder
│       │   └── __init__.py
│       ├── retrieve/                  # empty placeholder
│       │   └── __init__.py
│       ├── refine/                    # empty placeholder
│       │   └── __init__.py
│       ├── generate/                  # empty placeholder
│       │   └── __init__.py
│       └── evaluate/                  # empty placeholder
│           └── __init__.py
├── tests/
│   ├── conftest.py
│   ├── unit/ingest/
│   └── integration/ingest/
└── data/sample_docs/
```

### 1.3 Configuration

| Decision | Choice |
|----------|--------|
| Config class | `OpiKoSettings` (Pydantic Settings v2) |
| Env prefix | `OPIKO_` |
| Source profiles | YAML files in `profiles/` directory |

```python
class OpiKoSettings(BaseSettings):
    # General
    app_name: str = "opiko"
    log_level: str = "INFO"

    # PostgreSQL
    pg_host: str = "localhost"
    pg_port: int = 5432
    pg_user: str = "opiko"
    pg_password: str = "opiko"
    pg_database: str = "opiko"
    pg_pool_size: int = 10

    # MongoDB
    mongo_host: str = "localhost"
    mongo_port: int = 27017
    mongo_database: str = "opiko"
    mongo_pool_size: int = 10

    # Vector Store
    vector_provider: Literal["qdrant", "chroma"] = "qdrant"
    vector_host: str = "localhost"
    vector_port: int = 6333

    # Embedding
    embedding_provider: Literal["openai", "cohere", "local"] = "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimension: int = 1536
    embedding_batch_size: int = 100

    # Chunking
    chunk_size: int = 512
    chunk_overlap: int = 64
    chunking_strategy: Literal["semantic", "recursive"] = "semantic"

    # Enrichment
    enrichment_summary_enabled: bool = False
    enrichment_summary_provider: Literal["openai", "anthropic", "local"] = "openai"
    enrichment_entities_enabled: bool = False
    enrichment_entities_provider: Literal["spacy", "keybert", "llm"] = "spacy"
    enrichment_keywords_enabled: bool = False
    enrichment_keywords_provider: Literal["keybert", "tfidf", "llm"] = "keybert"

    # Pipeline
    max_concurrent_loads: int = 10
    write_batch_threshold: int = 100  # micro-batch above this
    write_batch_size: int = 50
    skip_failed_docs: bool = True

    # API Keys
    openai_api_key: str | None = None
    cohere_api_key: str | None = None
    anthropic_api_key: str | None = None

    # Telemetry
    otel_enabled: bool = False
    otel_endpoint: str = "http://localhost:4317"

    model_config = SettingsConfigDict(env_file=".env", env_prefix="OPIKO_")
```

### 1.4 Source Profiles

```yaml
# profiles/legal_docs.yaml
name: legal_docs
description: "Legal documents - larger chunks, thorough enrichment"
chunking:
  strategy: semantic
  chunk_size: 1024
  chunk_overlap: 128
enrichment:
  summary_enabled: true
  entities_enabled: true
  keywords_enabled: true
sources:
  - type: local
    path: ./data/legal/
  - type: s3
    bucket: opiko-legal
    prefix: contracts/
```

### 1.5 Docker Compose

| Service | Image | Port |
|---------|-------|------|
| opiko-app | python:3.12-slim | — |
| postgres | postgres:16 | 5432 |
| mongodb | mongo:7 | 27017 |
| qdrant | qdrant/qdrant | 6333, 6334 |

### 1.6 Testing & Quality

| Tool | Purpose |
|------|---------|
| pytest + pytest-asyncio | Testing |
| ruff | Linting + formatting |
| mypy (strict) | Type checking |
| Alembic | PG migrations |
| Coverage target | 80%+ |

---

## 2. Storage Architecture

### 2.1 PostgreSQL — Source of Truth

**Driver**: SQLAlchemy 2.0 (async) + asyncpg
**Migrations**: Alembic

#### Table: `documents`

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID | PK, default uuid4 |
| `source` | VARCHAR(1024) | File path, URL, S3 key |
| `file_type` | ENUM | pdf, docx, markdown, txt, html, url |
| `content_hash` | VARCHAR(64) | SHA-256 of raw content |
| `status` | ENUM | pending, loading, chunking, enriching, embedding, storing, completed, failed |
| `total_chunks` | INTEGER | Count after chunking |
| `profile` | VARCHAR(100) | Source profile name used |
| `created_at` | TIMESTAMPTZ | |
| `updated_at` | TIMESTAMPTZ | |

Indexes: `content_hash`, `status`, `source`, `created_at`

#### Table: `chunks`

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID | PK |
| `document_id` | UUID | FK → documents.id, ON DELETE CASCADE |
| `content` | TEXT | Full chunk text |
| `chunk_index` | INTEGER | Position within document |
| `content_hash` | VARCHAR(64) | SHA-256 of chunk content |
| `section_title` | VARCHAR(500) | Nearest heading |
| `page_number` | INTEGER | Nullable |
| `embedding_model` | VARCHAR(100) | Which model embedded this, nullable until embedded |
| `embedding_status` | ENUM | pending, processing, completed, failed |
| `enrichment_status` | ENUM | pending, processing, completed, failed, skipped |
| `parent_id` | UUID | Nullable, future parent-child |
| `created_at` | TIMESTAMPTZ | |

Indexes: `document_id`, `embedding_status`, `enrichment_status`, `content_hash`

#### Table: `ingest_jobs`

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID | PK |
| `status` | ENUM | running, completed, failed, partial |
| `profile` | VARCHAR(100) | Source profile used |
| `total_docs` | INTEGER | |
| `succeeded` | INTEGER | |
| `failed` | INTEGER | |
| `skipped` | INTEGER | |
| `started_at` | TIMESTAMPTZ | |
| `completed_at` | TIMESTAMPTZ | Nullable |
| `duration_seconds` | FLOAT | |

#### Table: `ingest_errors`

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID | PK |
| `job_id` | UUID | FK → ingest_jobs.id |
| `document_id` | UUID | FK → documents.id, nullable |
| `error_type` | VARCHAR(200) | Exception class name |
| `message` | TEXT | Error message |
| `traceback` | TEXT | Full traceback |
| `step` | ENUM | loading, chunking, enriching, embedding, storing |
| `created_at` | TIMESTAMPTZ | |

### 2.2 MongoDB — Flexible Metadata & Enrichment

**Driver**: Motor (async pymongo)

#### Collection: `document_metadata`

```json
{
  "document_id": "uuid",
  "raw_metadata": { },
  "custom_tags": ["tag1", "tag2"],
  "file_size_bytes": 12345,
  "page_count": 42,
  "language_detected": "en",
  "source_profile": "legal_docs",
  "extra": { }
}
```

Index: `document_id` (unique)

#### Collection: `chunk_enrichments`

```json
{
  "chunk_id": "uuid",
  "document_id": "uuid",
  "summary": "Auto-generated summary text",
  "entities": ["OpenAI", "GPT-4", "San Francisco"],
  "keywords": ["language model", "transformer", "attention"],
  "enrichment_versions": {
    "summary": { "provider": "openai", "model": "gpt-4o-mini", "version": "2024-01-01" },
    "entities": { "provider": "spacy", "model": "en_core_web_sm", "version": "3.7.0" },
    "keywords": { "provider": "keybert", "model": "all-MiniLM-L6-v2", "version": "1.0" }
  },
  "custom_annotations": { },
  "updated_at": "datetime"
}
```

Indexes: `chunk_id` (unique), `document_id`, `entities`, `keywords`

### 2.3 Vector Store — Embeddings Only

**Default**: Qdrant (self-hosted Docker)
**Collection strategy**: Separate collection per embedding model (e.g., `opiko_text-embedding-3-small`)

Each vector point:
```json
{
  "id": "chunk_uuid",
  "vector": [0.1, 0.2, ...],
  "payload": {
    "document_id": "uuid",
    "chunk_index": 0,
    "source": "path/to/file.pdf"
  }
}
```

Minimal payload in vector store — full data lives in PG and Mongo.

### 2.4 Cross-Store Consistency

Transactional coordinator ensures all-or-nothing writes:

```python
class StoreCoordinator:
    """Coordinates writes across PG, Mongo, and Vector Store."""

    async def write_document(self, doc, chunks, metadata):
        pg_session = await self.pg_pool.begin()
        try:
            # 1. Write to PG
            await self.pg_doc_repo.upsert(doc, session=pg_session)
            await self.pg_chunk_repo.bulk_insert(chunks, session=pg_session)
            # 2. Write to Mongo
            await self.mongo_metadata_repo.upsert(metadata)
            # 3. Commit PG
            await pg_session.commit()
        except Exception:
            await pg_session.rollback()
            # Compensate: delete from Mongo if PG rolled back
            await self.mongo_metadata_repo.delete(doc.id)
            raise
```

Note: Vector Store writes happen in background jobs (lazy embedding), so they're outside this transaction. If an embedding job fails, the chunk stays in PG with `embedding_status=failed` for retry.

---

## 3. Streaming Pipeline

### 3.1 Pipeline Architecture

```
[Source Discovery]
       ↓
[Async Queue: raw sources]
       ↓
[Document Loader Pool] ← concurrent, semaphore-limited
       ↓
[Async Queue: loaded documents]
       ↓
[Chunker] ← sequential per document
       ↓
[Async Queue: chunks]
       ↓
[Store Coordinator] ← adaptive batching (PG + Mongo write)
       ↓
[Background Job: Embedder] ← picks up chunks with embedding_status=pending
       ↓
[Vector Store write]
       ↓
[Background Job: Enricher] ← picks up chunks with enrichment_status=pending
       ↓
[Mongo enrichment update]
```

### 3.2 Async Queue Implementation

```python
import asyncio

class PipelineQueue[T]:
    """Typed async queue between pipeline stages."""

    def __init__(self, maxsize: int = 100):
        self._queue: asyncio.Queue[T | None] = asyncio.Queue(maxsize=maxsize)

    async def put(self, item: T) -> None: ...
    async def get(self) -> T | None: ...  # None = sentinel for shutdown
    async def close(self) -> None: ...    # Send sentinel
```

### 3.3 Adaptive Write Batching

- Documents with < `write_batch_threshold` chunks (default 100): buffer all, single batch write
- Documents with >= `write_batch_threshold` chunks: flush every `write_batch_size` (default 50) chunks
- Each batch write is atomic via StoreCoordinator

### 3.4 Concurrency Model

| Stage | Concurrency |
|-------|-------------|
| Source discovery | Single |
| Document loading | Concurrent (semaphore, default 10) |
| Chunking | Sequential per document |
| Store writes | Sequential per batch |
| Embedding (background) | Configurable batch concurrency |
| Enrichment (background) | Configurable batch concurrency |

---

## 4. Background Jobs

### 4.1 Embedding Job

- Polls PG for chunks where `embedding_status = pending`
- Batches chunks, calls configured embedder
- Writes vectors to Vector Store
- Updates PG `embedding_status` and `embedding_model`
- On failure: marks `embedding_status = failed` for retry
- Triggered after ingest, or manually via `opiko ingest embed`

### 4.2 Enrichment Job

- Polls PG for chunks where `enrichment_status = pending`
- Runs configured enrichers (summary, entities, keywords)
- Writes results to Mongo `chunk_enrichments`
- Updates PG `enrichment_status`
- Selective re-enrichment: only processes chunks missing specific enrichment types
- Triggered after ingest, or manually via `opiko ingest enrich`

### 4.3 Model Switch: Re-embedding

When embedding model changes:
1. Delete all vectors from old collection in Vector Store
2. Reset all chunks in PG to `embedding_status = pending`
3. Create new collection named after new model
4. Run embedding job — processes all chunks fresh

---

## 5. Repositories (Data Access Layer)

### 5.1 Repository Pattern

Rich repositories with query builders, pagination, and filtering.

```python
class PgDocumentRepo:
    async def create(self, doc: Document) -> Document: ...
    async def get_by_id(self, id: UUID) -> Document | None: ...
    async def get_by_hash(self, content_hash: str) -> Document | None: ...
    async def list(self, status: Status | None, limit: int, offset: int) -> list[Document]: ...
    async def update_status(self, id: UUID, status: Status) -> None: ...
    async def delete(self, id: UUID) -> None: ...  # hard delete
    async def count(self, status: Status | None = None) -> int: ...

class PgChunkRepo:
    async def bulk_insert(self, chunks: list[Chunk], session) -> None: ...
    async def get_by_document(self, document_id: UUID) -> list[Chunk]: ...
    async def get_pending_embedding(self, limit: int) -> list[Chunk]: ...
    async def get_pending_enrichment(self, limit: int) -> list[Chunk]: ...
    async def get_missing_enrichment(self, enrichment_type: str, limit: int) -> list[Chunk]: ...
    async def update_embedding_status(self, ids: list[UUID], status, model: str) -> None: ...
    async def update_enrichment_status(self, ids: list[UUID], status) -> None: ...
    async def delete_by_document(self, document_id: UUID) -> int: ...

class PgJobRepo:
    async def create(self, job: IngestJob) -> IngestJob: ...
    async def update(self, job: IngestJob) -> None: ...
    async def get_by_id(self, id: UUID) -> IngestJob | None: ...
    async def list(self, limit: int, offset: int) -> list[IngestJob]: ...
    async def get_failed_doc_ids(self, job_id: UUID) -> list[UUID]: ...

class MongoMetadataRepo:
    async def upsert(self, metadata: dict) -> None: ...
    async def get_by_document(self, document_id: UUID) -> dict | None: ...
    async def delete_by_document(self, document_id: UUID) -> None: ...
    async def search_by_tags(self, tags: list[str]) -> list[dict]: ...

class MongoEnrichmentRepo:
    async def upsert(self, enrichment: dict) -> None: ...
    async def bulk_upsert(self, enrichments: list[dict]) -> None: ...
    async def get_by_chunk(self, chunk_id: UUID) -> dict | None: ...
    async def get_by_document(self, document_id: UUID) -> list[dict]: ...
    async def delete_by_document(self, document_id: UUID) -> None: ...

class VectorChunkRepo:
    async def upsert(self, chunks: list[EmbeddedChunk]) -> None: ...
    async def delete_by_ids(self, ids: list[UUID]) -> None: ...
    async def delete_collection(self, name: str) -> None: ...
    async def create_collection(self, name: str, dimension: int) -> None: ...
    async def collection_exists(self, name: str) -> bool: ...
    async def search(self, vector: list[float], top_k: int, filters: dict | None) -> list[dict]: ...
```

---

## 6. Document Lifecycle

### 6.1 New Document

1. Loader extracts content → `Document` with `content_hash`
2. Check PG: does `content_hash` exist? → skip if yes
3. Write Document to PG (status: `loading` → `chunking`)
4. Write metadata to Mongo `document_metadata`
5. Chunk document → write Chunks to PG (status: `chunking` → `storing`)
6. Background: embed chunks → write to Vector Store
7. Background: enrich chunks → write to Mongo `chunk_enrichments`
8. Status: `completed`

### 6.2 Updated Document (content_hash changed)

1. Detect via content_hash mismatch in PG
2. Hard delete all old chunks from PG (CASCADE), Mongo enrichments, Vector Store
3. Re-process as new document

### 6.3 Deleted Document

1. Hard delete from all 3 stores:
   - PG: delete document + chunks (CASCADE)
   - Mongo: delete document_metadata + chunk_enrichments
   - Vector Store: delete all vectors for that document's chunks

---

## 7. CLI Commands

```
opiko ingest run --source ./data/ [--profile legal_docs]     # Run ingest pipeline
opiko ingest run --source s3://bucket/prefix/ --profile web   # S3 source
opiko ingest status                                           # List recent jobs
opiko ingest status <job_id>                                  # Job detail with per-doc status
opiko ingest retry <job_id>                                   # Re-run failed docs from a job
opiko ingest reset [--confirm]                                # Clear all data from all stores
opiko ingest embed                                            # Run pending embedding jobs
opiko ingest enrich                                           # Run pending enrichment jobs
opiko ingest enrich --type summary --force                    # Re-enrich specific type
opiko ingest watch --source ./data/ [--profile default]       # File watcher mode
opiko ingest validate                                         # Check all store connections
opiko health                                                  # Health check (PG + Mongo + Vector)
```

---

## 8. Observability

### 8.1 Logging: loguru

- Structured JSON for production, colored for dev
- Per-module log levels

### 8.2 Tracing: OpenTelemetry

Spans for each pipeline step:

```
ingest.pipeline
├── ingest.discover_sources
├── ingest.load_document (per doc)
├── ingest.chunk_document (per doc)
├── ingest.store_coordinator.write (per batch)
├── ingest.embed_job (background)
│   ├── ingest.embed_batch
│   └── ingest.vector_store.upsert
└── ingest.enrich_job (background)
    ├── ingest.enrich.summarize
    ├── ingest.enrich.extract_entities
    └── ingest.mongo.upsert
```

### 8.3 Health Check

`opiko health` and HTTP endpoint check:
- PostgreSQL connection
- MongoDB connection
- Vector Store connection
- Disk space (if local sources)

---

## 9. Key Dependencies

| Package | Purpose |
|---------|---------|
| `sqlalchemy[asyncio]` + `asyncpg` | PostgreSQL async ORM |
| `alembic` | PG schema migrations |
| `motor` | MongoDB async driver |
| `qdrant-client` | Vector store |
| `chromadb` | Alternative vector store |
| `pydantic` + `pydantic-settings` | Config, models |
| `loguru` | Logging |
| `click` | CLI |
| `opentelemetry-*` | Tracing |
| `httpx` | Async HTTP |
| `pymupdf` | PDF extraction |
| `python-docx` | DOCX extraction |
| `trafilatura` + `beautifulsoup4` | URL extraction |
| `boto3` | S3 access |
| `tiktoken` | Token counting |
| `sentence-transformers` | Local embeddings |
| `openai` | OpenAI API |
| `cohere` | Cohere API |
| `spacy` | NER |
| `keybert` | Keyword extraction |
| `pyyaml` | Profile config |
| `numpy` | Embeddings |
| `pytest` + `pytest-asyncio` | Testing |
| `ruff` | Linting |
| `mypy` | Type checking |

---

## 10. Acceptance Criteria

- [ ] Docker Compose starts all 4 services (app + PG + Mongo + Qdrant)
- [ ] Alembic migrations create all PG tables
- [ ] `opiko --help` and all subcommands respond
- [ ] PDF, DOCX, Markdown load from local, S3, and URLs
- [ ] Semantic chunking produces configurable chunks
- [ ] Chunks written to PG with correct status lifecycle
- [ ] Metadata written to Mongo `document_metadata`
- [ ] Background embedding job processes pending chunks → Vector Store
- [ ] Background enrichment job processes pending chunks → Mongo
- [ ] Incremental: unchanged docs skipped, updated docs re-chunked
- [ ] Deleted docs removed from all 3 stores
- [ ] Job tracking: `opiko ingest status` shows jobs, `retry` re-runs failed
- [ ] Source profiles override global config
- [ ] OpenTelemetry traces visible for each pipeline step
- [ ] `opiko ingest validate` checks all connections
- [ ] `opiko health` returns status of all stores
- [ ] Cross-store consistency: PG rollback cleans up Mongo
- [ ] `ruff`, `mypy`, `pytest` all pass, 80%+ coverage

---

## 11. Out of Scope

- Query processing (route, pre_retrieve)
- Search/retrieval (retrieve)
- Reranking (refine)
- LLM generation (generate)
- Evaluation (evaluate)
- Web UI / API endpoints
- Multi-tenancy (deferred)
- Parent-child chunk retrieval (schema ready, deferred)
