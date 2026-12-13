# OpiKo — Modular RAG System

A modular Retrieval-Augmented Generation system built in Python. Implements a complete **document ingestion pipeline** and **semantic search** with a **REST API**, backed by a tri-store architecture (PostgreSQL + MongoDB + Qdrant). Five additional RAG modules are planned.

**Status:** `ingest` and `retrieve` modules implemented, plus `api` layer (v0.1.0). Remaining modules (`route`, `pre_retrieve`, `refine`, `generate`, `evaluate`) exist as empty packages.

**Tech stack:** Python 3.13 · SQLAlchemy 2.0 (async) · Motor · Qdrant · Pydantic v2 · FastAPI · Uvicorn · Click · Chonkie · OpenTelemetry · Docker Compose

## Architecture

### System Flow

```
Document → ingest → PG + MongoDB + Qdrant
Query → route → pre_retrieve → retrieve → refine → generate → Response
                                                       ↓
                                                   evaluate
```

### Tri-Store Pattern

Each store has a distinct responsibility:

```
PostgreSQL (source of truth)        MongoDB (flexible data)         Qdrant (vector search)
├── documents                       ├── document_metadata           ├── collection per
│   id, source, file_type,          │   document_id, raw meta,      │   embedding model
│   content_hash, status            │   custom tags, flexible       │   (opiko_{model_name})
├── chunks                          │   fields                      │
│   id, document_id, content,       ├── chunk_enrichments           │   chunk_id → vector
│   chunk_index, content_hash,      │   chunk_id, summary,          │
│   embedding/enrichment status     │   entities, keywords          │
├── ingest_jobs                     └───────────────────────────     │
│   job_id, status, stats                                           │
├── ingest_errors                                                   │
│   error_id, job_id, step                                          │
├── credentials                                                     │
│   provider, encrypted_value                                       │
└── search_logs                                                     │
    query_id, query_text, strategy,                                 │
    results, latency_ms                                             │
```

Cross-store references use `document_id` and `chunk_id`. Writes are transactional across all three stores with compensation on failure.

### Ingest Pipeline

```
Source Discovery → [concurrent] → Document Loading → Deduplication (content_hash)
                                        ↓
                                    Chunking → [adaptive batching] → Store (PG + Mongo)
                                                                          ↓
                                                                 Background jobs:
                                                                 ├── Embedding → Qdrant
                                                                 └── Enrichment → Mongo (planned)
```

- **Concurrency:** concurrent document loading (semaphore-limited), sequential processing per document
- **Adaptive batching:** single batch for small documents, micro-batches (50 chunks) for large ones
- **Deduplication:** SHA-256 content hash, skip if already ingested
- **Document updates:** delete all old chunks, re-chunk and re-embed
- **Error handling:** skip + log per document, never crash the pipeline

### Retrieve Pipeline

```
Query Text → Embed → Build Filters (PG + Mongo) → Vector Search (Qdrant) → Hydrate (PG + Mongo) → SearchResponse
                                                                                                         ↓
                                                                                                   Log to PG
```

- **FilterBuilder:** queries PG (source, file_type, date range) and Mongo (tags, metadata) in parallel, AND-combines via set intersection
- **Short-circuit:** if filters match zero documents, skip vector search entirely
- **Hydrator:** fetches chunk content from PG and enrichments from Mongo via `TaskGroup`, preserves Qdrant score ordering
- **SearchLogger:** persists query + results to PG `search_logs` table; failures never propagate

### Document Status Lifecycle

```
pending → loading → chunking → enriching → embedding → storing → completed
                                                                → failed
```

## Features

### Document Loading

Five loaders with auto-detection via `LoaderRegistry`:

| Loader | Formats | Backend |
|--------|---------|---------|
| `PdfLoader` | `.pdf` | PyMuPDF |
| `DocxLoader` | `.docx` | python-docx |
| `MarkdownLoader` | `.md`, `.txt`, `.html` | Built-in |
| `UrlLoader` | `http://`, `https://` | httpx + BeautifulSoup |
| `CloudLoader` | `s3://` | aiobotocore |

### Chunking

Powered by the [Chonkie](https://github.com/chonkie-ai/chonkie) library:

| Strategy | Description | Default |
|----------|-------------|---------|
| `recursive` | Hierarchical splitting on text boundaries | Yes (512 tokens, 50 overlap) |
| `semantic` | Sentence-aware boundary detection | — |

### Embedding

Three providers, selected via `OPIKO_EMBEDDING_PROVIDER`:

| Provider | Model Default | Dimensions | Backend |
|----------|--------------|------------|---------|
| `openai` | `text-embedding-3-small` | 1536 | OpenAI API |
| `cohere` | `embed-english-v3.0` | 1024 | Cohere API v2 |
| `local` | `all-MiniLM-L6-v2` | 384 | sentence-transformers |

API key resolution: environment variable → encrypted credential in DB → error.

Embeddings run as a background job with batch processing and retry (tenacity, max 3 attempts with exponential backoff).

### Storage

**PostgreSQL** (6 tables): `documents`, `chunks`, `ingest_jobs`, `ingest_errors`, `credentials`, `search_logs`
- Repository classes: `PgDocumentRepo`, `PgChunkRepo`, `PgJobRepo`, `PgCredentialRepo`, `PgSearchLogRepo`
- Credentials encrypted with Fernet (cryptography)
- Managed by Alembic migrations

**MongoDB** (2 collections): `document_metadata`, `chunk_enrichments`
- Repository classes: `MongoMetadataRepo`, `MongoEnrichmentRepo`
- Indexed on `document_id`, `chunk_id`, `custom_tags`

**Qdrant** (dynamic collections): one collection per embedding model (`opiko_{model_name}`)
- Repository class: `QdrantVectorStore` (implements `BaseVectorStore` ABC)
- Cosine distance, gRPC transport

### CLI Commands

```
opiko --version                              # Show version
opiko health                                 # Health check (PG + Mongo + Qdrant)
opiko serve [--host] [--port] [--reload]     # Start FastAPI server (default 0.0.0.0:8000)

opiko ingest run --source PATH [--profile]   # Run ingest pipeline
opiko ingest status [JOB_ID]                 # List jobs or show job details
opiko ingest retry JOB_ID [--profile]        # Retry failed documents
opiko ingest embed                           # Run pending embedding jobs
opiko ingest enrich [--type TYPE] [--force]  # Run enrichments
opiko ingest watch --source DIR [--profile]  # Watch directory for changes
opiko ingest validate                        # Health check alias
opiko ingest reset [--confirm]               # Clear all data from all stores

opiko retrieve search QUERY [--top-k] [--threshold] [--collection] [--filter-source] [--filter-type]
opiko retrieve history [--limit]             # Show recent search history
```

### API Endpoints

Start the API server with `opiko serve` (or `make serve`). Swagger UI at `http://localhost:8000/docs`.

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/health` | Tri-store health check (200/503) |
| `POST` | `/ingest/run` | Run ingest pipeline |
| `GET` | `/ingest/jobs` | List ingest jobs |
| `GET` | `/ingest/jobs/{id}` | Job details with errors |
| `POST` | `/ingest/jobs/{id}/retry` | Retry failed documents |
| `POST` | `/ingest/embed` | Run pending embeddings |
| `POST` | `/ingest/enrich` | Run enrichments |
| `POST` | `/ingest/reset` | Clear all stores (requires `confirm: true`) |
| `GET` | `/ingest/documents` | List documents |
| `GET` | `/ingest/documents/{id}` | Document details with chunks |
| `POST` | `/retrieve/search` | Semantic search |
| `GET` | `/retrieve/history` | Search log list (paginated) |
| `GET` | `/retrieve/history/{query_id}` | Search log detail |

### Source Profiles

YAML-based configuration presets in `profiles/`. Use with `--profile`:

| Profile | Chunk Size | Overlap | Strategy | Description |
|---------|-----------|---------|----------|-------------|
| `default` | 512 | 50 | recursive | General-purpose |
| `legal_docs` | 256 | 100 | recursive | Fine-grained for legal text |
| `web_content` | 1024 | 50 | semantic | Large chunks for web scrapes |

### Health Checks

Concurrent health probes across all three stores. Reports status and latency (ms) for each.

```
$ opiko health
postgresql  ok   12ms
mongodb     ok    8ms
qdrant      ok    5ms
```

## Quick Start

### Prerequisites

- Python 3.13
- [uv](https://docs.astral.sh/uv/) package manager
- Docker & Docker Compose

### Setup

```bash
# Clone and install
git clone <repo-url> && cd OpiKo
uv sync

# Start backing services
docker compose up -d

# Run database migrations
uv run alembic upgrade head

# Configure environment
cp .env.example .env
# Edit .env — set OPIKO_OPENAI_API_KEY (or OPIKO_COHERE_API_KEY) for embeddings
```

### Ingest Documents

```bash
# Ingest a directory
uv run opiko ingest run --source ./docs

# Ingest a URL
uv run opiko ingest run --source "https://example.com/article"

# Ingest with a profile
uv run opiko ingest run --source ./contracts --profile legal_docs

# Run embeddings (background job)
uv run opiko ingest embed

# Check job status
uv run opiko ingest status
```

### Search Documents

```bash
# Search via CLI
uv run opiko retrieve search "what are the key findings?"

# Search with options
uv run opiko retrieve search "contract terms" --top-k 10 --threshold 0.5 --filter-type pdf

# View search history
uv run opiko retrieve history
```

### Start the API Server

```bash
# Start server
uv run opiko serve                          # default: 0.0.0.0:8000
uv run opiko serve --port 9000 --reload     # custom port + auto-reload

# Search via API
curl -X POST http://localhost:8000/retrieve/search \
  -H "Content-Type: application/json" \
  -d '{"query": "what are the key findings?", "top_k": 5}'
```

## Configuration

All environment variables use the `OPIKO_` prefix. Defaults are development-ready.

### PostgreSQL

| Variable | Default | Description |
|----------|---------|-------------|
| `OPIKO_PG_HOST` | `localhost` | Hostname |
| `OPIKO_PG_PORT` | `5432` | Port |
| `OPIKO_PG_USER` | `opiko` | Username |
| `OPIKO_PG_PASSWORD` | `opiko` | Password |
| `OPIKO_PG_DATABASE` | `opiko` | Database name |
| `OPIKO_PG_POOL_SIZE` | `10` | Connection pool size |
| `OPIKO_PG_MAX_OVERFLOW` | `10` | Max overflow connections |

### MongoDB

| Variable | Default | Description |
|----------|---------|-------------|
| `OPIKO_MONGO_HOST` | `localhost` | Hostname |
| `OPIKO_MONGO_PORT` | `27017` | Port |
| `OPIKO_MONGO_USER` | `opiko` | Username |
| `OPIKO_MONGO_PASSWORD` | `opiko` | Password |
| `OPIKO_MONGO_DATABASE` | `opiko` | Database name |
| `OPIKO_MONGO_AUTH_SOURCE` | `opiko` | Auth source |
| `OPIKO_MONGO_MAX_POOL_SIZE` | `50` | Max pool size |
| `OPIKO_MONGO_MIN_POOL_SIZE` | `10` | Min pool size |

### Qdrant

| Variable | Default | Description |
|----------|---------|-------------|
| `OPIKO_QDRANT_HOST` | `localhost` | Hostname |
| `OPIKO_QDRANT_PORT` | `6333` | REST API port |
| `OPIKO_QDRANT_GRPC_PORT` | `6334` | gRPC port |

### Embedding

| Variable | Default | Description |
|----------|---------|-------------|
| `OPIKO_EMBEDDING_PROVIDER` | `openai` | Provider: `openai`, `cohere`, `local` |
| `OPIKO_EMBEDDING_MODEL` | `text-embedding-3-small` | Model identifier |
| `OPIKO_EMBEDDING_DIMENSIONS` | `1536` | Output vector dimensions |
| `OPIKO_EMBEDDING_BATCH_SIZE` | `100` | Batch size per API call |
| `OPIKO_OPENAI_API_KEY` | — | OpenAI API key |
| `OPIKO_COHERE_API_KEY` | — | Cohere API key |
| `OPIKO_CREDENTIAL_ENCRYPTION_KEY` | — | Fernet key for DB-stored credentials |

### Chunking

| Variable | Default | Description |
|----------|---------|-------------|
| `OPIKO_CHUNKING_STRATEGY` | `recursive` | `recursive` or `semantic` |
| `OPIKO_CHUNK_SIZE` | `512` | Target chunk size (tokens) |
| `OPIKO_CHUNK_OVERLAP` | `50` | Overlap between chunks (tokens) |

### Retrieve

| Variable | Default | Description |
|----------|---------|-------------|
| `OPIKO_RETRIEVE_TOP_K` | `5` | Default max results per search |
| `OPIKO_RETRIEVE_SCORE_THRESHOLD` | `0.3` | Minimum similarity score (0-1) |
| `OPIKO_RETRIEVE_COLLECTION` | — | Override Qdrant collection (auto-derived if unset) |
| `OPIKO_RETRIEVE_EMBEDDING_PROVIDER` | — | Override embedding provider (falls back to ingest settings) |
| `OPIKO_RETRIEVE_EMBEDDING_MODEL` | — | Override embedding model (falls back to ingest settings) |

### Pipeline

| Variable | Default | Description |
|----------|---------|-------------|
| `OPIKO_PIPELINE_CONCURRENCY` | `4` | Max concurrent document loads |
| `OPIKO_PIPELINE_BATCH_SIZE` | `50` | Processing batch size |
| `OPIKO_WRITE_BATCH_THRESHOLD` | `100` | Chunk count triggering micro-batching |
| `OPIKO_WRITE_BATCH_SIZE` | `50` | Micro-batch size for writes |

### Logging & Telemetry

| Variable | Default | Description |
|----------|---------|-------------|
| `OPIKO_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `OPIKO_LOG_FORMAT` | `json` | `json` or `text` |
| `OPIKO_OTEL_ENABLED` | `false` | Enable OpenTelemetry tracing |
| `OPIKO_OTEL_ENDPOINT` | `http://localhost:4317` | OTLP receiver endpoint |
| `OPIKO_OTEL_SERVICE_NAME` | `opiko` | Service name in traces |

## Project Structure

```
src/opiko/
├── cli.py                          # Click CLI (opiko command)
├── health.py                       # Multi-store health checker
├── shared/
│   ├── config.py                   # OpiKoSettings (Pydantic v2)
│   ├── exceptions.py               # Exception hierarchy
│   ├── logging.py                  # Loguru + JSON setup
│   ├── profiles.py                 # Source profile loader
│   └── telemetry.py                # OpenTelemetry setup
├── ingest/
│   ├── models.py                   # Domain models (Document, Chunk, IngestJob, etc.)
│   ├── pipeline.py                 # IngestPipeline orchestration
│   ├── coordinator.py              # Cross-store transactional writes
│   ├── queue.py                    # Async queue abstraction
│   ├── tracker.py                  # Pipeline progress tracking
│   ├── db/
│   │   ├── connections.py          # ConnectionManager (PG, Mongo, Qdrant)
│   │   ├── pg_session.py           # SQLAlchemy async session factory
│   │   ├── pg_models.py            # ORM models (5 tables)
│   │   └── mongo_client.py         # Motor client + index setup
│   ├── loaders/
│   │   ├── base.py                 # BaseLoader ABC
│   │   ├── registry.py             # LoaderRegistry + factory
│   │   ├── pdf.py                  # PDF (PyMuPDF)
│   │   ├── docx.py                 # DOCX (python-docx)
│   │   ├── markdown.py             # Markdown / TXT / HTML
│   │   ├── url.py                  # URL (httpx + BeautifulSoup)
│   │   └── cloud.py                # S3 (aiobotocore)
│   ├── chunking/
│   │   ├── base.py                 # BaseChunker ABC
│   │   ├── chonkie_adapter.py      # Chonkie library wrapper
│   │   └── factory.py              # get_chunker()
│   ├── embeddings/
│   │   ├── base.py                 # BaseEmbedder ABC
│   │   ├── openai.py               # OpenAI provider
│   │   ├── cohere.py               # Cohere provider
│   │   ├── local.py                # sentence-transformers provider
│   │   └── factory.py              # get_embedder() + key resolution
│   ├── repositories/
│   │   ├── pg_base.py              # Shared session management
│   │   ├── pg_document.py          # PgDocumentRepo
│   │   ├── pg_chunk.py             # PgChunkRepo
│   │   ├── pg_job.py               # PgJobRepo
│   │   ├── pg_credential.py        # PgCredentialRepo (Fernet encryption)
│   │   ├── mongo_metadata.py       # MongoMetadataRepo
│   │   ├── mongo_enrichment.py     # MongoEnrichmentRepo
│   │   └── vector_store.py         # BaseVectorStore + QdrantVectorStore
│   ├── jobs/
│   │   ├── embed_job.py            # Background embedding processor
│   │   └── enrich_job.py           # (stub)
│   └── enrichment/                 # (stubs — planned)
│       ├── base.py
│       ├── summarizer.py
│       ├── extractor.py
│       └── scheduler.py
├── retrieve/
│   ├── models.py                   # SearchQuery, SearchResponse, EnrichedResult
│   ├── engine.py                   # SearchEngine orchestrator
│   ├── filters.py                  # FilterBuilder (PG + Mongo → Qdrant)
│   ├── hydrator.py                 # ResultHydrator (PG + Mongo)
│   ├── embeddings.py               # get_query_embedder() factory
│   ├── logger.py                   # SearchLogger (PG search_logs)
│   ├── repository.py               # PgSearchLogRepo
│   └── db/
│       └── pg_models.py            # SearchLogModel ORM
├── api/
│   ├── app.py                      # create_app() factory + lifespan
│   ├── deps.py                     # Dependency injection
│   ├── schemas.py                  # API request/response models
│   └── routers/
│       ├── health.py               # GET /health
│       ├── ingest.py               # /ingest/* endpoints
│       └── retrieve.py             # /retrieve/* endpoints
├── route/                          # (planned)
├── pre_retrieve/                   # (planned)
├── refine/                         # (planned)
├── generate/                       # (planned)
└── evaluate/                       # (planned)
```

## Development

```bash
# Install dependencies
make dev                # uv sync

# Run tests (143 tests, 65%+ coverage required)
make test               # uv run pytest

# Lint
make lint               # uv run ruff check + format check

# Type check
make typecheck          # uv run mypy src/

# Docker services
make docker-up          # docker compose up -d
make docker-down        # docker compose down

# Database
make migrate            # uv run alembic upgrade head
make migrate-create     # Create new migration (interactive)

# API server
make serve              # uv run opiko serve

# Operations
make health             # uv run opiko health
make validate           # uv run opiko ingest validate
make reset              # Clear all data (no confirmation prompt)
```

### Docker Services

| Service | Image | Ports |
|---------|-------|-------|
| `postgres` | `postgres:16` | 5432 |
| `mongodb` | `mongo:7` | 27017 |
| `qdrant` | `qdrant/qdrant` | 6333 (REST), 6334 (gRPC) |

## Roadmap

| Module | Status | Description |
|--------|--------|-------------|
| `ingest` | Implemented | Document loading, chunking, embedding, tri-store writes |
| `retrieve` | Implemented | Vector search, filter building, result hydration, search logging |
| `api` | Implemented | FastAPI REST layer for ingest, retrieve, and health |
| `route` | Planned | Query classification and routing |
| `pre_retrieve` | Planned | Query transformation and expansion |
| `refine` | Planned | Result re-ranking and filtering |
| `generate` | Planned | LLM response generation with context |
| `evaluate` | Planned | Response quality scoring and feedback |

### Next Up

- **Hybrid search** — combine dense vector search with sparse (BM25) retrieval
- **`refine` module** — result re-ranking and filtering
- **`generate` module** — LLM response generation with retrieved context

## Support

OpiKo is built and maintained in the open. If it helps your work, consider
sponsoring continued development — it directly funds new modules, maintenance,
and documentation.

[![Sponsor](https://img.shields.io/badge/Sponsor-%E2%9D%A4-db61a2?logo=github-sponsors&logoColor=white)](https://github.com/sponsors/middleeastsoftware)

You can also support the project without spending anything:

- ⭐ **Star the repo** to help others discover it
- 🐛 **Report bugs** and open well-scoped issues
- 🔀 **Contribute** fixes, modules, or documentation via pull requests
