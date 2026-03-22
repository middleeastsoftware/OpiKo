# Unpushed Changes

## Summary

This batch adds 10 RAG intelligence enhancements (pre-retrieval query transformation, HyDE, multi-query expansion, query routing, hybrid search, parent-child chunking, contextual chunking, chunk merging, multi-stage reranking, entity boosting, context compression) plus a full MCP server exposing all OpiKo capabilities to AI agents. All features are opt-in via runtime settings overrides, defaulting to off for backward compatibility. ~70 new files, ~100 new tests, 595 total tests passing.

## Commits

No commits yet — all changes are uncommitted working tree modifications.

| SHA (short) | Message | Scope |
|-------------|---------|-------|
| (uncommitted) | All changes staged in working tree | all |

## Changed Files

### `src/opiko/shared/`
- **`config.py`** — Adds 18 new `OPIKO_*` settings for chunking, pre-retrieve, route, refine, and hybrid search features.
- **`settings_registry.py`** — Registers all new settings as `safe` or `careful` for runtime DB overrides.
- **`exceptions.py`** — Adds `PreRetrieveError` and `RouteError` exception classes.
- **`rrf.py`** *(new)* — Reciprocal Rank Fusion utility for merging ranked result lists from multiple search sources.

### `src/opiko/pre_retrieve/` *(new module)*
- **`models.py`** — `TransformedQuery` and `TransformResult` frozen Pydantic models.
- **`base.py`** — `BaseQueryTransformer` ABC interface.
- **`rewriter.py`** — LLM-based query rewriting transformer.
- **`hyde.py`** — HyDE (Hypothetical Document Embedding) transformer.
- **`multi_query.py`** — Multi-query expansion transformer generating 3-5 query variations.
- **`pipeline.py`** — `PreRetrievePipeline` orchestrating transformers with latency tracking.
- **`factory.py`** — Factory dispatching `rewrite`, `hyde`, or `multi_query` strategy.

### `src/opiko/route/` *(new module)*
- **`models.py`** — `RouteDecision` model (strategy, confidence, reasoning).
- **`base.py`** — `BaseRouter` ABC interface.
- **`rule_router.py`** — Regex-based heuristic router (quoted terms → keyword, questions → vector).
- **`llm_router.py`** — LLM-based query classifier via `complete_json()`.
- **`factory.py`** — Factory returning `RuleRouter` (default) or `LLMRouter`.

### `src/opiko/ingest/`
- **`models.py`** — Adds `parent_child_enabled`, `parent_size`, `child_size`, `contextual_enabled`, `context_mode` to `ChunkingConfig`. Adds parent_size > child_size validation.
- **`chunking/chonkie_adapter.py`** — Adds two-pass parent-child chunking and context header injection.
- **`chunking/factory.py`** — Passes new chunking config fields from settings.
- **`repositories/pg_chunk.py`** — Adds `get_parents()` method and `skip_parents` param to `get_pending_embedding`.
- **`jobs/embed_job.py`** — Skips parent chunks during embedding when parent-child is enabled.

### `src/opiko/retrieve/`
- **`models.py`** — Adds `parent_content` to `EnrichedResult`, `strategy` to `SearchQuery`.
- **`hydrator.py`** — Adds parent expansion step fetching parent chunk content.
- **`sparse.py`** *(new)* — `PgSparseSearcher` using PostgreSQL full-text search (`ts_rank_cd`).
- **`hybrid.py`** *(new)* — `HybridSearchEngine` combining dense + sparse via RRF.

### `src/opiko/refine/`
- **`models.py`** — Adds `RerankStage`, `merge_enabled`, `merge_max_distance`, `entity_boost_enabled`, `entity_boost_weight`, `rerank_stages` to `RefineConfig`.
- **`pipeline.py`** — Adds 4 new pipeline steps: adjacent merge, entity boost, multi-stage rerank cascade, LLM compression.
- **`filters/merge.py`** *(new)* — `AdjacentMerger` merging consecutive chunks from same document.
- **`filters/entity_boost.py`** *(new)* — `EntityBooster` boosting scores based on entity/keyword overlap.
- **`compressor.py`** *(new)* — `LLMCompressor` extracting query-relevant sentences.

### `src/opiko/api/`
- **`deps.py`** — Adds `get_pre_retrieve_pipeline`, `get_query_router`, `get_search_engine_or_hybrid` dependencies using dual `SettingsDep`/`SettingsResolverDep` pattern.
- **`routers/retrieve.py`** — Integrates routing, pre-retrieval, multi-query RRF merge into search endpoint.
- **`schemas.py`** — Adds `parent_content`, `original_query`, `route_decision` to API response schemas.

### `src/opiko/mcp/` *(new module)*
- **`server.py`** — FastMCP server with tri-store lifespan management.
- **`tools.py`** — 15 MCP tools: search, ingest, embed, enrich, evaluate, health, credentials, settings, documents, collections.
- **`resources.py`** — `opiko://health` and `opiko://collections` MCP resources.

### `src/opiko/cli.py`
- Adds `mcp-serve` command with `--transport` (stdio/sse), `--host`, `--port` options.

### `alembic/versions/`
- **`l3m4n5o6p7q8_add_chunks_content_tsvector_gin_index.py`** *(new)* — GIN index on `to_tsvector('english', content)` for full-text search.

### `docs/`
- **`integration-tests.sh`** *(new)* — curl-based E2E integration test script.
- **`rag-enhancements-explained.md`** *(new)* — Non-technical explanation of all features.
- **`mcp-server-guide.md`** *(new)* — MCP server setup guide with Claude Desktop config.
- **`plans/2026-03-22-rag-enhancements-addendum.md`** *(new)* — Detailed gap analysis for 6 additional RAG features.

### `tests/`
- 30 new test files across `unit/ingest/`, `unit/retrieve/`, `unit/refine/`, `unit/pre_retrieve/`, `unit/route/`, `unit/mcp/`, `unit/shared/`.
- 3 modified test files fixing dependency overrides and settings count assertions.

## New Features

- Adds **query rewriting** pre-retrieval transformer that rewrites ambiguous queries for better search.
- Adds **HyDE** (Hypothetical Document Embedding) that generates imagined answers and searches with those.
- Adds **multi-query expansion** generating 3-5 query variations with RRF merge.
- Adds **query routing** (rule-based and LLM-based) classifying queries into vector/keyword/hybrid strategies.
- Adds **hybrid search** combining dense vector search with PostgreSQL full-text keyword search via RRF.
- Adds **parent-child chunking** splitting documents into large parent + small child chunks for precision with context.
- Adds **contextual chunking** prepending document source name to each chunk before embedding.
- Adds **intelligent chunk merging** combining adjacent chunks from same document in refine pipeline.
- Adds **multi-stage reranking** cascading multiple rerankers (e.g., cross-encoder → Cohere) with decreasing top-N.
- Adds **entity/keyword boosting** using chunk enrichments to boost relevance scores.
- Adds **context compression** using LLM to extract only query-relevant sentences from chunks.
- Adds **MCP server** (`opiko mcp-serve`) exposing 15 tools and 2 resources for AI agent integration.
- Adds **runtime settings overrides** for all new features via `PUT /settings/overrides` API.

## Bug Fixes

- Fixes PG sparse search query failing with asyncpg when collection parameter is NULL (splits into two query variants).

## Refactors & Internal Changes

- Extends `ResultHydrator` to accept `settings` parameter for parent expansion configuration.
- Extends `RefinePipeline` step ordering to support 4 new configurable steps between dedup and reranking.
- Adds `_ctx_parts()` helper pattern in MCP tools for clean lifespan context extraction.
- Separates `_search_impl()` as testable standalone function from MCP tool decorator.

## Breaking Changes

None. All features default to disabled. Existing behavior is unchanged when no new settings are configured.

## Migration Notes

- Run `make migrate` (or `uv run alembic upgrade head`) to apply the GIN index migration for hybrid search.
- Run `uv sync` to install the new `fastmcp` dependency.
- Store an OpenAI API key via `POST /credentials` (provider: "openai", name: "default") for LLM-based features.
- For MCP integration, add OpiKo to Claude Desktop config (`claude_desktop_config.json`).

## Open TODOs

None.
