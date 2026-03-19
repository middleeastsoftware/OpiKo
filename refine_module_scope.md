# OpiKo — Refine Module Scope Document

## Overview

The **refine** module takes retrieve results and improves them through filtering, deduplication, and reranking before passing to generation. Optionally compresses context.

### Contract

```
refine: list[retrieve.EnrichedResult] → list[refine.RankedChunk]
```

---

## 1. Refine Pipeline

### 1.1 Sequential Flow (Fixed Order)

```
list[EnrichedResult]
    → Filter (duplicate removal + quality filtering)
        → Rerank (cross-encoder / API / LLM scoring)
            → [Optional] Compress (LLM context compression)
                → Top-N or threshold selection
                    → list[RankedChunk]
```

Each step is independently toggleable via config. The order is always: filter → rerank → compress.

### 1.2 Capabilities

| Step | Description | Default |
|------|-------------|---------|
| **Filtering** | Remove duplicates (hash + semantic), irrelevant, low-quality chunks | On |
| **Reranking** | Re-score chunks with cross-encoder or LLM | On |
| **Compression** | LLM extracts only relevant sentences from chunks | Off (configurable) |

---

## 2. Filtering

### 2.1 Duplicate Detection

Two-layer deduplication:

1. **Content hash**: exact match on chunk `content_hash` — O(1) lookup
2. **Semantic similarity**: cosine similarity between chunk embeddings — drop if similarity > configurable threshold (default 0.95)

### 2.2 Quality Filtering

- Remove chunks below retrieve's score threshold (already filtered, but double-check)
- Remove chunks with empty or very short content (< configurable min_length)

---

## 3. Reranking

### 3.1 Providers (All Swappable)

| Provider | Implementation | Backend |
|----------|---------------|---------|
| `cohere` | Cohere Rerank API | `cohere` SDK |
| `cross-encoder` | Local cross-encoder model | `sentence-transformers` CrossEncoder |
| `llm` | LLM-based relevance scoring | OpenAI / Anthropic API |

Selected via `OPIKO_REFINE_RERANK_PROVIDER`.

### 3.2 Reranker Interface

```python
class BaseReranker(ABC):
    @abstractmethod
    async def rerank(
        self, query: str, chunks: list[EnrichedResult]
    ) -> list[tuple[EnrichedResult, float]]:
        """Rerank chunks, return (chunk, rerank_score) pairs sorted by score desc."""
        ...
```

### 3.3 Output Selection

Configurable — top_n OR threshold:

- `refine_top_n`: return top N chunks after reranking (e.g., 3)
- `refine_rerank_threshold`: return all chunks above this rerank score
- If both set: apply threshold first, then cap at top_n

---

## 4. Context Compression (Optional)

When enabled:
- LLM reads each chunk + original query
- Extracts only the sentences relevant to the query
- Replaces chunk content with compressed version
- Reduces token usage in generation step

Provider: same LLM config as generation (OpenAI / Anthropic), configurable separately.

Default: **off**. Enable via `OPIKO_REFINE_COMPRESS_ENABLED=true`.

---

## 5. Models

`src/opiko/refine/models.py`:

```python
class RankedChunk:
    """Output of the refine module."""
    chunk_id: UUID
    document_id: UUID
    content: str                        # original or compressed
    original_score: float               # from retrieve (vector similarity)
    rerank_score: float | None          # from reranker, None if reranking skipped
    rank: int                           # final position (1-based)
    source: str
    file_type: str
    section_title: str | None
    page_number: int | None
    summary: str | None
    entities: list[str] | None
    keywords: list[str] | None
    is_compressed: bool                 # True if context compression was applied
    compressed_content: str | None      # compressed version, None if not compressed

class RefineConfig:
    """Runtime config for a refine run."""
    filter_enabled: bool = True
    dedup_hash: bool = True
    dedup_semantic: bool = True
    dedup_threshold: float = 0.95
    min_chunk_length: int = 20
    rerank_enabled: bool = True
    rerank_provider: str = "cohere"     # cohere | cross-encoder | llm
    rerank_model: str | None = None
    top_n: int | None = 3
    rerank_threshold: float | None = None
    compress_enabled: bool = False
    compress_provider: str = "openai"
    compress_model: str | None = None

class RefineResult:
    """Complete refine response."""
    query_text: str
    input_count: int                    # chunks received from retrieve
    output_count: int                   # chunks after refine
    steps_applied: list[str]            # ["filter", "rerank"] or ["filter", "rerank", "compress"]
    ranked_chunks: list[RankedChunk]
    latency_ms: float
```

---

## 6. Configuration

```
OPIKO_REFINE_FILTER_ENABLED=true
OPIKO_REFINE_DEDUP_SEMANTIC_THRESHOLD=0.95
OPIKO_REFINE_MIN_CHUNK_LENGTH=20
OPIKO_REFINE_RERANK_ENABLED=true
OPIKO_REFINE_RERANK_PROVIDER=cohere          # cohere | cross-encoder | llm
OPIKO_REFINE_RERANK_MODEL=                   # provider-specific model name
OPIKO_REFINE_TOP_N=3
OPIKO_REFINE_RERANK_THRESHOLD=               # empty = disabled
OPIKO_REFINE_COMPRESS_ENABLED=false
OPIKO_REFINE_COMPRESS_PROVIDER=openai
OPIKO_REFINE_COMPRESS_MODEL=
```

---

## 7. Refine Logging (PG)

#### Table: `refine_logs`

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID | PK |
| `search_log_id` | UUID | FK → search_logs.id (links to retrieve) |
| `query_text` | TEXT | Original query |
| `input_chunk_ids` | UUID[] | Chunks received from retrieve |
| `input_scores` | FLOAT[] | Original retrieve scores |
| `output_chunk_ids` | UUID[] | Chunks after refine |
| `output_rerank_scores` | FLOAT[] | Rerank scores |
| `steps_applied` | VARCHAR[] | ["filter", "rerank", "compress"] |
| `rerank_provider` | VARCHAR(50) | Provider used |
| `input_count` | INTEGER | |
| `output_count` | INTEGER | |
| `latency_ms` | FLOAT | |
| `created_at` | TIMESTAMPTZ | |

Index: `created_at`, `search_log_id`

---

## 8. Project Layout

```
src/opiko/refine/
├── __init__.py
├── models.py              # RankedChunk, RefineConfig, RefineResult
├── pipeline.py            # RefinePipeline — orchestrates filter → rerank → compress
├── filters/
│   ├── __init__.py
│   ├── dedup.py           # HashDedup + SemanticDedup
│   └── quality.py         # MinLength, ScoreThreshold filters
├── rerankers/
│   ├── __init__.py
│   ├── base.py            # BaseReranker ABC
│   ├── cohere.py          # CohereReranker
│   ├── cross_encoder.py   # CrossEncoderReranker (local)
│   ├── llm.py             # LLMReranker (OpenAI/Anthropic)
│   └── factory.py         # get_reranker()
├── compressor.py          # ContextCompressor (optional, LLM-based)
├── logger.py              # RefineLogger — writes to refine_logs
└── repository.py          # PgRefineLogRepo
```

---

## 9. CLI Commands

```
opiko refine test "my query" [--top-n 3] [--provider cohere] [--no-filter] [--compress]
    # Runs retrieve → refine on the query, shows ranked results
opiko refine history [--limit 20]
    # Shows recent refine logs
```

---

## 10. API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/refine/run` | Refine a set of retrieve results (body: query + results + config) |
| `GET` | `/refine/history` | Recent refine logs (pagination) |
| `GET` | `/refine/history/{id}` | Single refine log detail |

Note: In the full pipeline, refine is called automatically after retrieve. These standalone endpoints are for testing and debugging.

---

## 11. Observability

OTel spans:
```
refine.pipeline
├── refine.filter
│   ├── refine.filter.hash_dedup
│   └── refine.filter.semantic_dedup
├── refine.rerank
│   └── refine.rerank.{provider}
├── refine.compress (if enabled)
└── refine.log
```

---

## 12. Key Dependencies (New)

| Package | Purpose |
|---------|---------|
| `cohere` | Cohere Rerank API (already in project for embeddings) |
| `sentence-transformers` | CrossEncoder models (already in project) |

No new dependencies — reuses existing packages.

---

## 13. Acceptance Criteria

- [ ] Filter removes exact duplicates (hash) and near-duplicates (semantic > 0.95)
- [ ] Filter removes short/empty chunks
- [ ] Cohere reranker works via API
- [ ] Cross-encoder reranker works locally
- [ ] LLM reranker works via OpenAI/Anthropic
- [ ] Top-N selection works
- [ ] Rerank threshold selection works
- [ ] Context compression works when enabled (off by default)
- [ ] Refine logs persisted in PG `refine_logs` table
- [ ] Pipeline: filter → rerank → compress runs sequentially
- [ ] CLI `opiko refine test "query"` works
- [ ] API `POST /refine/run` works
- [ ] OTel spans for each refine step
- [ ] Alembic migration for `refine_logs` table

---

## 14. Out of Scope

- Diversity selection / MMR (deferred)
- Adaptive step ordering (always sequential)
- Generate module integration (separate scope)
- Evaluator feedback (separate scope)
