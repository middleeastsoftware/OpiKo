# OpiKo — Modular RAG System

## Current Focus: `retrieve` module + API layer

`ingest` module is complete. See `indexing_module_scope.md` for its spec.
Now implementing `retrieve` + FastAPI API layer. See `retrieve_module_scope.md` for spec.
Other modules exist as empty packages — do NOT implement them yet.

## System Flow

```
Document → ingest → PG + MongoDB + Qdrant                     ✅ DONE
Query → [route] → [pre_retrieve] → retrieve → refine → generate → Response
                                      ↑
                                   CURRENT
```

## Storage Architecture (3 Layers)

```
PostgreSQL (source of truth)          MongoDB (flexible data)           Qdrant (vector search)
├── documents                         ├── document_metadata              ├── collection per
├── chunks (with content)             ├── chunk_enrichments              │   embedding model
├── ingest_jobs                       └───────────────────────           │   chunk_id → vector
├── ingest_errors                                                       │
├── credentials                                                         │
└── search_logs  ← NEW                                                  │
```

## Serving Architecture

```
CLI (Click)  ──→  Service Layer (IngestPipeline, SearchEngine)  ←── API (FastAPI + uvicorn)
                           ↓
                    Repositories / Stores (PG + Mongo + Qdrant)
```

- **CLI**: testing, admin operations, ingest runs
- **API**: production serving, retrieve queries, OpenAPI docs at /docs
- Both share the same service layer — no logic duplication

## Module Contracts

```
- ingest:        ingest.Document → list[ingest.Chunk] → list[ingest.EmbeddedChunk] → PG + Mongo + Qdrant  ✅
- retrieve:      retrieve.SearchQuery → list[retrieve.EnrichedResult] (hydrated from all 3 stores)         🔜
- refine:        list[retrieve.EnrichedResult] → list[refine.RankedChunk]                                  # future
- generate:      Query + list[refine.RankedChunk] → generate.Response                                     # future
- evaluate:      generate.Response → evaluate.Score                                                        # future
- pre_retrieve:  Query → list[pre_retrieve.TransformedQuery]                                               # future
- route:         Query → route.Decision                                                                    # shelved
```

## Naming Convention

| Category | Pattern | Example |
|----------|---------|---------|
| Display name | OpiKo | README, docs, UI |
| Python package | `opiko` | `from opiko.retrieve.models import SearchQuery` |
| Modules | Action verbs | `ingest`, `retrieve`, `refine`, `generate`, `evaluate`, `pre_retrieve`, `route` |
| Types/Models | Module-scoped | `retrieve.SearchQuery`, `retrieve.EnrichedResult` |
| Interfaces | `Base` + noun | `BaseLoader`, `BaseEmbedder`, `BaseVectorStore` |
| Repositories | Store prefix + noun + `Repo` | `PgDocumentRepo`, `PgSearchLogRepo` |
| API routers | Module name | `/ingest/*`, `/retrieve/*`, `/health` |
| Config class | `OpiKoSettings` | env prefix: `OPIKO_` |
| CLI | `opiko ingest run`, `opiko retrieve search`, `opiko serve` |

## Tech Stack

- Python 3.13, uv + pyproject.toml
- Modular monolith under `src/opiko/`
- **PostgreSQL**: SQLAlchemy 2.0 (async) + asyncpg, Alembic
- **MongoDB**: Motor (async pymongo)
- **Qdrant**: qdrant-client (gRPC)
- **API**: FastAPI + uvicorn
- Pydantic Settings v2 + .env (prefix `OPIKO_`)
- loguru + OpenTelemetry
- Click for CLI
- Chonkie for chunking
- Docker Compose: opiko-api + postgres + mongodb + qdrant
- pytest + ruff + mypy

## Architecture Principles

- 3 storage layers, each with clear responsibility
- Service layer shared between CLI and API — no logic duplication
- Repository pattern for data access
- Connection pool per store, managed by ConnectionManager
- Swappable providers behind abstract interfaces
- Async-first design
- Config-driven with source profiles
- Types live in their owning module's `models.py`
- Error handling: skip + log, never crash

## Conventions

- Type hints everywhere (mypy strict)
- Pydantic v2 models, frozen=True for data contracts
- SQLAlchemy models in `db/` subpackage, Pydantic models in `models.py`
- Abstract base classes in `base.py` within each subpackage
- Tests mirror source: `tests/unit/`, `tests/integration/`
- Every Claude Code prompt requires a plan before execution
