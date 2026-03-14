# Modular RAG System — Indexing Module Scope Document

## Project Overview

This document defines the complete scope for the **Indexing Module** (Module 1 of 7) in a modular RAG system. It serves as the authoritative task specification for implementation.

### System Architecture (7 Modules)

1. **Indexing** ← this document
2. Router
3. Pre-retrieval
4. Retrieval
5. Post-retrieval
6. Generation
7. Evaluator

---

## 1. Project Setup & Infrastructure

### 1.1 Package Management & Python

| Decision | Choice |
|----------|--------|
| Package manager | **uv + pyproject.toml** |
| Python version | **3.12** |
| Project structure | **Modular monolith** — single repo, each module is a Python package under `src/` |

### 1.2 Project Layout

```
modular-rag/
├── pyproject.toml
├── uv.lock
├── .env
├── .env.example
├── Dockerfile
├── docker-compose.yml
├── Makefile
├── README.md
├── src/
│   └── modular_rag/
│       ├── __init__.py
│       ├── cli.py                  # Click CLI entry point
│       ├── config.py               # Pydantic Settings
│       ├── shared/                  # Shared utilities, interfaces, base classes
│       │   ├── __init__.py
│       │   ├── interfaces.py        # Abstract base classes / protocols
│       │   ├── models.py            # Shared Pydantic models (Document, Chunk, etc.)
│       │   └── logging.py           # loguru configuration
│       ├── indexing/                 # Module 1
│       │   ├── __init__.py
│       │   ├── pipeline.py          # Orchestrates the indexing flow
│       │   ├── loaders/             # Document loaders
│       │   │   ├── __init__.py
│       │   │   ├── base.py          # BaseLoader interface
│       │   │   ├── pdf_loader.py
│       │   │   ├── docx_loader.py
│       │   │   ├── markdown_loader.py
│       │   │   ├── url_loader.py
│       │   │   └── cloud_loader.py  # S3/GCS
│       │   ├── chunking/            # Chunking strategies
│       │   │   ├── __init__.py
│       │   │   ├── base.py          # BaseChunker interface
│       │   │   ├── semantic.py      # Semantic chunking (primary)
│       │   │   └── recursive.py     # Fallback recursive splitter
│       │   ├── embeddings/          # Embedding providers
│       │   │   ├── __init__.py
│       │   │   ├── base.py          # BaseEmbedder interface
│       │   │   ├── openai.py
│       │   │   ├── cohere.py
│       │   │   └── local.py         # HuggingFace / sentence-transformers
│       │   ├── enrichment/          # Metadata enrichment
│       │   │   ├── __init__.py
│       │   │   ├── summarizer.py    # Auto-summary per chunk
│       │   │   └── entity_extractor.py  # Keyword/entity tagging
│       │   ├── stores/              # Vector store adapters
│       │   │   ├── __init__.py
│       │   │   ├── base.py          # BaseVectorStore interface
│       │   │   ├── qdrant.py
│       │   │   ├── chroma.py
│       │   │   └── weaviate.py
│       │   └── tracker.py           # Incremental indexing state tracker
│       ├── router/                   # Module 2 (future)
│       ├── pre_retrieval/            # Module 3 (future)
│       ├── retrieval/                # Module 4 (future)
│       ├── post_retrieval/           # Module 5 (future)
│       ├── generation/               # Module 6 (future)
│       └── evaluator/                # Module 7 (future)
├── tests/
│   ├── conftest.py
│   ├── unit/
│   │   └── indexing/
│   └── integration/
│       └── indexing/
└── data/
    └── sample_docs/                  # Test documents
```

### 1.3 Configuration Management

| Decision | Choice |
|----------|--------|
| Config system | **Pydantic Settings v2 + .env** |
| Secret management | `.env` file (git-ignored), `.env.example` committed |
| Config validation | Pydantic validators with clear error messages |

**Config structure:**

```python
class Settings(BaseSettings):
    # General
    app_name: str = "modular-rag"
    log_level: str = "INFO"
    
    # Embedding
    embedding_provider: Literal["openai", "cohere", "local"] = "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimension: int = 1536
    embedding_batch_size: int = 100
    
    # Chunking
    chunk_size: int = 512
    chunk_overlap: int = 64
    chunking_strategy: Literal["semantic", "recursive"] = "semantic"
    
    # Vector Store
    vector_store_provider: Literal["qdrant", "chroma", "weaviate"] = "qdrant"
    vector_store_host: str = "localhost"
    vector_store_port: int = 6333
    collection_name: str = "default"
    
    # Document Sources
    local_docs_path: str = "./data/documents"
    s3_bucket: str | None = None
    s3_region: str | None = None
    
    # API Keys
    openai_api_key: str | None = None
    cohere_api_key: str | None = None
    
    # Indexing
    max_concurrent_tasks: int = 10
    skip_failed_docs: bool = True
    
    model_config = SettingsConfigDict(env_file=".env", env_prefix="RAG_")
```

### 1.4 Logging

| Decision | Choice |
|----------|--------|
| Framework | **loguru** |
| Format | Structured JSON for production, colored for dev |
| Levels | DEBUG / INFO / WARNING / ERROR per module |

### 1.5 CLI Entry Point

| Decision | Choice |
|----------|--------|
| Framework | **Click** |
| Commands | `index run`, `index status`, `index reset`, `index add-source` |

### 1.6 Testing & Code Quality

| Decision | Choice |
|----------|--------|
| Testing | **pytest** with async support (pytest-asyncio) |
| Linting | **ruff** (replaces flake8, isort, black) |
| Type checking | **mypy** (strict mode) |
| Pre-commit | Yes — ruff + mypy hooks |
| Coverage target | 80%+ for indexing module |

### 1.7 Docker

| Decision | Choice |
|----------|--------|
| Strategy | **Docker from day 1** |
| Compose services | app, qdrant (default vector DB), redis (optional cache) |
| Base image | `python:3.12-slim` |
| Dev workflow | `docker compose up` starts everything |

---

## 2. Document Ingestion

### 2.1 Supported Document Types

| Type | Library | Priority |
|------|---------|----------|
| **PDF** | `pymupdf` (PyMuPDF) | Launch |
| **DOCX** | `python-docx` | Launch |
| **Markdown / TXT** | Built-in + `markdown-it-py` | Launch |

### 2.2 Document Sources

| Source | Implementation | Priority |
|--------|---------------|----------|
| **Local filesystem** | `pathlib` + `watchdog` (optional) | Launch |
| **S3 / GCS** | `boto3` / `google-cloud-storage` | Launch |
| **URLs** | `httpx` + `beautifulsoup4` + `trafilatura` | Launch |

### 2.3 Loader Interface

```python
from abc import ABC, abstractmethod
from modular_rag.shared.models import RawDocument

class BaseLoader(ABC):
    @abstractmethod
    async def load(self, source: str) -> list[RawDocument]:
        """Load documents from a source path/URL."""
        ...
    
    @abstractmethod
    def supports(self, source: str) -> bool:
        """Check if this loader handles the given source."""
        ...
```

### 2.4 Corpus & Scale

| Parameter | Value |
|-----------|-------|
| Expected corpus size | **Tens of thousands+ documents** |
| Document size range | Mixed (KB to 100+ pages) |
| Language | **English only** |
| Incremental indexing | **Yes** — add, update, delete support |
| Deduplication | Hash-based (content hash per document) |
| Idempotency | Re-indexing same document = no duplicates |

---

## 3. Chunking Strategy

### 3.1 Primary Strategy

| Decision | Choice |
|----------|--------|
| Primary chunker | **Semantic chunking** (embedding-based sentence grouping) |
| Fallback chunker | Recursive character splitter |
| Chunk size | **Configurable per pipeline** (default: 512 tokens) |
| Chunk overlap | Configurable (default: 64 tokens) |
| Structure-aware | Respect headers, tables, code blocks where possible |

### 3.2 Semantic Chunking Approach

1. Split document into sentences
2. Compute embeddings for each sentence
3. Calculate cosine similarity between consecutive sentences
4. Split at points where similarity drops below a configurable threshold
5. Merge small chunks to meet minimum size

### 3.3 Chunker Interface

```python
from abc import ABC, abstractmethod
from modular_rag.shared.models import RawDocument, Chunk

class BaseChunker(ABC):
    @abstractmethod
    async def chunk(self, document: RawDocument) -> list[Chunk]:
        """Split a document into chunks."""
        ...
```

### 3.4 Parent-Child Relationships

| Decision | Choice |
|----------|--------|
| Small-to-big strategy | **Deferred** — design the data model to support it later |
| Chunk `parent_id` field | Include in schema now, nullable |

---

## 4. Embedding

### 4.1 Provider Strategy

| Decision | Choice |
|----------|--------|
| Architecture | **Swappable providers behind abstract interface** |
| API-based | OpenAI, Cohere, Voyage AI |
| Local | sentence-transformers / HuggingFace |
| Default provider | OpenAI `text-embedding-3-small` |
| Dimension | Provider-dependent, stored in config |
| Batch size | Configurable (default: 100) |

### 4.2 Embedder Interface

```python
from abc import ABC, abstractmethod
import numpy as np

class BaseEmbedder(ABC):
    @abstractmethod
    async def embed(self, texts: list[str]) -> np.ndarray:
        """Embed a batch of texts. Returns array of shape (n, dim)."""
        ...
    
    @property
    @abstractmethod
    def dimension(self) -> int:
        """Return the embedding dimension."""
        ...
    
    @property
    @abstractmethod
    def model_name(self) -> str:
        """Return the model identifier."""
        ...
```

---

## 5. Vector Store

### 5.1 Store Strategy

| Decision | Choice |
|----------|--------|
| Architecture | **Swappable stores behind abstract interface** |
| Default store | **Qdrant** (self-hosted via Docker) |
| Additional adapters | ChromaDB, Weaviate (implement interface) |
| Hosting | **Self-hosted (Docker)** |
| Hybrid search | **Interface supports it**, not required at launch |
| Multi-tenancy | Collection-per-namespace approach |

### 5.2 Vector Store Interface

```python
from abc import ABC, abstractmethod
from modular_rag.shared.models import Chunk, SearchResult

class BaseVectorStore(ABC):
    @abstractmethod
    async def upsert(self, chunks: list[Chunk]) -> None:
        """Insert or update chunks with their embeddings."""
        ...
    
    @abstractmethod
    async def delete(self, ids: list[str]) -> None:
        """Delete chunks by ID."""
        ...
    
    @abstractmethod
    async def search(
        self, 
        query_vector: list[float], 
        top_k: int = 10,
        filters: dict | None = None
    ) -> list[SearchResult]:
        """Search for similar chunks."""
        ...
    
    @abstractmethod
    async def create_collection(self, name: str, dimension: int) -> None:
        """Create a new collection/index."""
        ...
```

---

## 6. Metadata & Enrichment

### 6.1 Base Metadata (per chunk)

Extracted automatically during indexing:

| Field | Type | Description |
|-------|------|-------------|
| `chunk_id` | `str` | UUID, unique identifier |
| `document_id` | `str` | UUID of parent document |
| `source` | `str` | File path, URL, or S3 key |
| `page_number` | `int \| None` | Page number (PDFs, DOCX) |
| `section_title` | `str \| None` | Nearest heading/section |
| `created_at` | `datetime` | Document creation timestamp |
| `modified_at` | `datetime` | Last modified timestamp |
| `indexed_at` | `datetime` | When this chunk was indexed |
| `content_hash` | `str` | SHA-256 of chunk content |
| `chunk_index` | `int` | Position within document |
| `total_chunks` | `int` | Total chunks in document |
| `parent_id` | `str \| None` | Reserved for future parent-child |

### 6.2 Enrichment Metadata (recommended additions)

| Field | Type | Description | Rationale |
|-------|------|-------------|-----------|
| `summary` | `str` | Auto-generated 1-2 sentence summary | Improves retrieval by providing dense semantic signal; useful for multi-hop queries where the chunk text alone may not match the query phrasing |
| `entities` | `list[str]` | Extracted named entities (people, orgs, concepts) | Enables entity-based filtering and boosts keyword matching in hybrid search |
| `keywords` | `list[str]` | Top-k extracted keywords/key phrases | Supports BM25/keyword leg of hybrid search; helps when user queries use synonyms |

### 6.3 Enrichment Strategy

- **Summary generation**: Use LLM (configurable — OpenAI, Anthropic, local) to generate per-chunk summaries during indexing
- **Entity extraction**: Use spaCy NER or LLM-based extraction
- **Keyword extraction**: Use KeyBERT or TF-IDF based extraction
- Enrichment is **optional and configurable** — can be toggled on/off per pipeline run

---

## 7. Pipeline Orchestration

### 7.1 Pipeline Flow

```
Source Discovery
    → Document Loading (async, per-loader)
        → Content Extraction (text, metadata)
            → Chunking (semantic, configurable)
                → Enrichment (summary, entities, keywords — optional)
                    → Embedding (batched, async)
                        → Vector Store Upsert (batched)
                            → State Tracking (mark as indexed)
```

### 7.2 Execution Model

| Decision | Choice |
|----------|--------|
| Concurrency | **asyncio-based** |
| Max concurrent tasks | Configurable (default: 10) |
| Batch embedding | Yes — collect chunks, embed in batches |
| Progress tracking | loguru + optional progress callback |

### 7.3 Incremental Indexing

| Feature | Implementation |
|---------|---------------|
| State tracking | SQLite or JSON file tracking `{document_id, content_hash, indexed_at}` |
| Add detection | New files not in state tracker |
| Update detection | Content hash mismatch |
| Delete detection | Files in tracker but not in source |
| Idempotency | Same content hash = skip re-indexing |

### 7.4 Error Handling

| Decision | Choice |
|----------|--------|
| Strategy | **Skip failed documents + log error** |
| Failed doc logging | loguru ERROR with document path, error type, traceback |
| Retry | No automatic retry (user can re-run) |
| Partial failure | Pipeline continues; summary report at end |

---

## 8. Key Dependencies

### Core

| Package | Purpose |
|---------|---------|
| `pydantic` + `pydantic-settings` | Config, data models |
| `loguru` | Logging |
| `click` | CLI |
| `httpx` | Async HTTP client |
| `numpy` | Embedding arrays |

### Document Loading

| Package | Purpose |
|---------|---------|
| `pymupdf` | PDF extraction |
| `python-docx` | DOCX extraction |
| `beautifulsoup4` + `trafilatura` | URL/HTML extraction |
| `boto3` | S3 access |
| `google-cloud-storage` | GCS access |

### Chunking & Embedding

| Package | Purpose |
|---------|---------|
| `tiktoken` | Token counting (OpenAI compatible) |
| `sentence-transformers` | Local embeddings + semantic chunking |
| `openai` | OpenAI embeddings API |
| `cohere` | Cohere embeddings API |

### Enrichment

| Package | Purpose |
|---------|---------|
| `spacy` | NER / entity extraction |
| `keybert` | Keyword extraction |

### Vector Store

| Package | Purpose |
|---------|---------|
| `qdrant-client` | Qdrant adapter |
| `chromadb` | ChromaDB adapter |
| `weaviate-client` | Weaviate adapter |

### Dev / Testing

| Package | Purpose |
|---------|---------|
| `pytest` + `pytest-asyncio` | Testing |
| `ruff` | Linting + formatting |
| `mypy` | Type checking |

---

## 9. Acceptance Criteria

The Indexing module is complete when:

- [ ] Project scaffolding works: `uv sync`, `docker compose up`, CLI responds
- [ ] PDF, DOCX, and Markdown documents load successfully from local, S3/GCS, and URLs
- [ ] Semantic chunking produces configurable-size chunks with proper boundaries
- [ ] At least 2 embedding providers work (OpenAI + one other)
- [ ] At least 2 vector stores work (Qdrant + one other)
- [ ] Incremental indexing correctly detects adds, updates, and deletes
- [ ] Metadata (source, page, section, timestamps) is stored with each chunk
- [ ] Enrichment (summary, entities, keywords) works when enabled
- [ ] Async pipeline processes 1000+ documents without crashes
- [ ] Failed documents are skipped and logged, pipeline continues
- [ ] `pytest` passes with 80%+ coverage on indexing module
- [ ] `ruff` and `mypy` pass with no errors
- [ ] Docker Compose starts app + Qdrant with one command
- [ ] CLI commands work: `index run`, `index status`, `index reset`

---

## 10. Out of Scope (for this module)

- Query processing (Module 2-3)
- Search/retrieval logic (Module 4)
- Reranking (Module 5)
- LLM generation (Module 6)
- Quality evaluation (Module 7)
- Web UI / API endpoints (separate concern)
- Authentication / multi-user (separate concern)
- Parent-child chunk retrieval (deferred, schema ready)
