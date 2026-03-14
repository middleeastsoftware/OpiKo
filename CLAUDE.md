# OpiKo — Modular RAG System

## System Flow

```
Document → ingest → VectorStore
Query → route → pre_retrieve → retrieve → refine → generate → Response
                                                        ↓
                                                    evaluate → (feedback to pre_retrieve or generate)
```

## Module Contracts

Each module has a strict input/output contract. Never violate these boundaries.
Types are module-scoped — each module owns its types.

```
- ingest:        ingest.Document → list[ingest.Chunk] → list[ingest.EmbeddedChunk] → VectorStore
- route:         route.Query → route.Decision (semantic_search | keyword | hybrid | skip_retrieval)
- pre_retrieve:  route.Query → list[pre_retrieve.TransformedQuery] (expansion, HyDE, decomposition)
- retrieve:      pre_retrieve.TransformedQuery → list[retrieve.Result] (with scores)
- refine:        list[retrieve.Result] → list[refine.RankedChunk] (reranked, filtered, compressed)
- generate:      route.Query + list[refine.RankedChunk] → generate.Response (with citations)
- evaluate:      generate.Response → evaluate.Score (faithfulness, relevance, answer quality)
```

## Naming Convention

| Category | Pattern | Example |
|----------|---------|---------|
| Display name | OpiKo | README, docs, UI |
| Python package | `opiko` | `from opiko.ingest import Chunk` |
| Modules | Action verbs | `ingest`, `route`, `pre_retrieve`, `retrieve`, `refine`, `generate`, `evaluate` |
| Types/Models | Module-scoped, short nouns | `ingest.Chunk`, `retrieve.Result`, `generate.Response` |
| Interfaces | `Base` + noun | `BaseLoader`, `BaseChunker`, `BaseEmbedder`, `BaseStore` |
| Factories | `get_` + noun | `get_embedder()`, `get_store()`, `get_loader()` |
| Config class | `OpiKoSettings` | env prefix: `OPIKO_` |
| CLI command | `opiko` | `opiko ingest run`, `opiko ingest status` |
| Docker image | `opiko` | `opiko:latest` |

### Module → Package Mapping

| # | Module | Package | Owned Types |
|---|--------|---------|-------------|
| 1 | Ingest | `opiko.ingest` | `Document`, `Chunk`, `EmbeddedChunk` |
| 2 | Route | `opiko.route` | `Query`, `Decision` |
| 3 | Pre-retrieve | `opiko.pre_retrieve` | `TransformedQuery` |
| 4 | Retrieve | `opiko.retrieve` | `Result`, `ScoredChunk` |
| 5 | Refine | `opiko.refine` | `RankedChunk` |
| 6 | Generate | `opiko.generate` | `Response`, `Citation` |
| 7 | Evaluate | `opiko.evaluate` | `Score`, `Feedback` |
| — | Shared | `opiko.shared` | `OpiKoSettings`, logging, base types |

### Rules

- Types live in their owning module's `models.py`, NOT in a central shared file
- Cross-module imports reference the source module: `from opiko.ingest.models import EmbeddedChunk`
- `opiko.shared` holds only truly shared concerns: config, logging, abstract protocols
- No type prefixes — it's `ingest.Chunk` not `IngestChunk`, `retrieve.Result` not `RetrievalResult`
- Singular package names — `opiko.ingest` not `opiko.ingestion`

## Tech Stack

- Python 3.13, uv + pyproject.toml
- Modular monolith under `src/opiko/`
- Pydantic Settings v2 + .env for config
- loguru for logging
- Click for CLI
- asyncio-based pipeline
- Docker from day 1 (docker-compose with app + vector DB)
- pytest + ruff + mypy for quality

## Architecture Principles

- Each module is a separate package under `src/opiko/`
- Swappable providers behind abstract interfaces (Protocol or ABC)
- All external services (embedding APIs, vector DBs) accessed through interfaces
- Async-first design
- Config-driven: chunk size, embedding model, vector store — all configurable
- Modules communicate only through the defined contracts above

## Conventions

- Type hints everywhere (mypy strict)
- Pydantic models for all data structures
- Abstract base classes in `base.py` within each subpackage
- Tests mirror source structure under `tests/unit/` and `tests/integration/`
- Error handling: skip + log, never crash the pipeline
