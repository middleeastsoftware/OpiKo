# OpiKo RAG Enhancements Addendum

> **Document Type:** Gap analysis addendum — RAG functionality enhancements
> **Date:** 2026-03-22
> **Parent Document:** `2026-03-21-production-gap-analysis.md`
> **Status:** Draft for review

---

## Overview

Six additional RAG functionality gaps not covered in the original production gap analysis. These focus on retrieval quality improvements that leverage OpiKo's existing infrastructure — in many cases, the schema, abstractions, or config stubs already exist but lack implementation.

---

### Category A: Core RAG Intelligence (continued)

---

#### A6. Contextual Chunking (Late Chunking)

**Priority:** High | **Effort:** M | **Status:** Not implemented

OpiKo's `ChonkieChunker` (`ingest/chunking/chonkie_adapter.py`) splits `Document.content` into text segments without preserving any document-level context. Each chunk is embedded in isolation — it has no awareness of the document's topic, the section it came from, or surrounding content. This is a well-documented weakness of naive chunking.

**The problem:**

| Scenario | What happens now | What should happen |
|----------|------------------|-------------------|
| Chunk says "this policy applies to all employees" | Embedded as-is — "this" and "the policy" have no referent | Chunk is prepended with document title + section heading for context |
| Chunk from middle of a legal doc | Embedding captures local words only | Embedding captures "this is a clause from Employment Agreement Section 4.2" |
| Two chunks with identical wording from different docs | Nearly identical embeddings, indistinguishable | Different embeddings because document context differs |

**What's needed:**

| Component | Description | Impact |
|-----------|-------------|--------|
| **Context header injection** | Prepend each chunk with document title + section heading before embedding | High — immediately improves embedding quality with zero model changes |
| **Document summary prefix** | Generate a 1-2 sentence document summary, prepend to every chunk from that doc | High — gives each chunk document-level awareness |
| **Late chunking (Jina-style)** | Embed the full document through a long-context model, then extract per-chunk embeddings from the full-document representation | Very High — state-of-the-art, but requires long-context embedding models |
| **Sliding window context** | Include N tokens from previous/next chunk as context (beyond overlap) | Medium — lightweight improvement |

**Industry reference:** Jina AI's "Late Chunking" paper (2024) demonstrated 15-25% retrieval improvement on standard benchmarks. Anthropic's contextual retrieval approach (prepending document summaries to chunks) showed similar gains. LlamaIndex's `SentenceWindowNodeParser` implements the sliding window variant.

**Implementation notes:**
- **Easiest win**: Context header injection. The `ChonkieChunker.chunk()` method already receives the full `Document` — extract metadata (source filename, any detected title) and prepend to `chunk.content` before embedding. Embedding uses the enriched content; storage keeps both raw and contextualized versions.
- The existing enrichment pipeline already generates document-level summaries via `OpenAISummarizer` — these could be reused as document summary prefixes.
- `BaseChunker` interface (`ingest/chunking/base.py`) needs no changes — the context injection happens inside the chunker implementation.
- Config: `OPIKO_CHUNKING_CONTEXTUAL_ENABLED` (bool), `OPIKO_CHUNKING_CONTEXT_MODE` (header | summary | window).
- Late chunking (Jina-style) is a longer-term goal requiring model support — start with header injection.

---

#### A7. Parent-Child Retrieval

**Priority:** High | **Effort:** S | **Status:** Schema ready, not implemented

The chunks table has a `parent_id` column (self-referential FK with `ON DELETE SET NULL`), full ORM relationships (`parent`, `children`), and a domain model field (`Chunk.parent_id: UUID | None`). The scope document explicitly marks this as "future parent-child." **The infrastructure is 100% ready — zero schema or model changes needed.**

**The problem:**

Small chunks improve retrieval precision (better semantic match), but lose surrounding context. Large chunks preserve context but reduce precision. Parent-child retrieval solves this trade-off:

```
Parent chunk (e.g., 1024 tokens — full section)
├── Child chunk 1 (e.g., 256 tokens — paragraph)
├── Child chunk 2 (e.g., 256 tokens — paragraph)  ← vector search matches THIS
└── Child chunk 3 (e.g., 256 tokens — paragraph)

Search matches child → Return parent (with full section context)
```

**What's needed:**

| Component | Description | Impact |
|-----------|-------------|--------|
| **Two-pass chunking** | First pass: large parent chunks (1024 tokens). Second pass: small child chunks (256 tokens) with `parent_id` set. | High — enables precision retrieval with context return |
| **Child-to-parent expansion** | After vector search returns child chunks, fetch their parents and return parent content instead (or alongside) | High — dramatically improves context completeness |
| **Configurable return mode** | Return child only, parent only, or child-with-parent-context | Medium — flexibility for different use cases |

**Industry reference:** LlamaIndex's `AutoMergingRetriever` and LangChain's `ParentDocumentRetriever` both implement this pattern. Standard practice in production RAG systems. Typical improvement: 10-20% on answer completeness metrics.

**Implementation notes:**
- **Chunking**: Modify `ChonkieChunker` to run two passes when enabled. First pass creates parent chunks, second pass creates child chunks with `parent_id` set. Both stored in PG.
- **Embedding**: Only child chunks are embedded in Qdrant — parents are retrieval targets, not search targets.
- **Retrieval**: After `SearchEngine` gets vector results (child IDs), a new `ParentExpander` component fetches parent content via `PgChunkRepo`. The ORM relationship `ChunkModel.parent` already supports this.
- **Hydrator**: `ResultHydrator` needs a mode flag — return child content, parent content, or merged.
- Config: `OPIKO_CHUNKING_PARENT_CHILD_ENABLED` (bool), `OPIKO_CHUNKING_PARENT_SIZE` (1024), `OPIKO_CHUNKING_CHILD_SIZE` (256), `OPIKO_RETRIEVE_RETURN_MODE` (child | parent | merged).
- **Existing code to reuse**: `PgChunkRepo.get_by_ids()`, `ChunkModel.parent` relationship, `Chunk.parent_id` field — all ready.

---

#### A8. Metadata-Aware Retrieval

**Priority:** High | **Effort:** M | **Status:** Infrastructure exists, not leveraged

OpiKo's enrichment pipeline produces three types of chunk-level metadata stored in MongoDB's `chunk_enrichments` collection: **summaries**, **entities** (named entities), and **keywords**. The `ResultHydrator` fetches these in parallel with PG data and attaches them to `EnrichedResult` objects — but only *after* retrieval. **This rich metadata is never used to improve retrieval itself.**

Currently, the `FilterBuilder` (`retrieve/filters.py`) only queries MongoDB's `document_metadata` collection (custom tags, raw metadata) for pre-search filtering. Chunk-level enrichments are invisible to the search pipeline.

**The problem:**

| What OpiKo has | How it's used | How it could be used |
|----------------|---------------|----------------------|
| Chunk summaries | Displayed in results | Embed summaries alongside content for richer vector representation |
| Chunk entities (e.g., "PostgreSQL", "OAuth 2.0") | Displayed in results | Entity-match boosting: if query mentions an entity found in chunk enrichments, boost that chunk's score |
| Chunk keywords | Displayed in results | Keyword-match filtering: pre-filter to chunks whose keywords overlap with query terms |

**What's needed:**

| Component | Description | Impact |
|-----------|-------------|--------|
| **Entity-based boosting** | After vector search, boost scores of chunks whose entities match query entities (extracted via NER on the query) | High — dramatically improves precision for entity-heavy queries |
| **Keyword pre-filtering** | Before or alongside vector search, filter to chunks whose keywords overlap with query keywords | Medium — reduces noise in results |
| **Summary-augmented embeddings** | When embedding chunks, concatenate the chunk summary to create a richer embedding | High — improves embedding quality with zero model changes |
| **Enrichment-based reranking** | Add an enrichment-aware reranker that scores based on entity/keyword overlap in addition to semantic similarity | Medium — a lightweight reranking signal |

**Industry reference:** Microsoft's GraphRAG and RAPTOR both use entity-enriched retrieval. Hybrid retrieval with metadata signals is standard in enterprise RAG (Pinecone, Weaviate documentation). Entity-boosted retrieval can improve precision by 15-30% on entity-heavy queries.

**Implementation notes:**
- **Entity boosting**: Implement as a new refine step (after vector search, before/during reranking). Query the `MongoEnrichmentRepo.get_by_chunk_ids()` for result chunks, extract entities, compute overlap with query entities, apply score boost.
- **Keyword pre-filtering**: Extend `FilterBuilder` to query `chunk_enrichments` collection (not just `document_metadata`). Add a keyword overlap filter that returns chunk IDs, combined with existing document_id filters via intersection.
- **Summary-augmented embeddings**: Modify the embedding job (`jobs/embed_job.py`) to fetch chunk summaries from Mongo before embedding. Concatenate `summary + "\n" + content` as the embedding input.
- **Existing code to reuse**: `MongoEnrichmentRepo.get_by_chunk_ids()`, `FilterBuilder._build_mongo_filters()`, `EnrichedResult` model (already has entities, keywords, summary fields).
- Config: `OPIKO_RETRIEVE_ENTITY_BOOST_ENABLED` (bool), `OPIKO_RETRIEVE_ENTITY_BOOST_FACTOR` (float, default 1.2), `OPIKO_RETRIEVE_KEYWORD_FILTER_ENABLED` (bool).

---

#### A9. Multi-Stage Reranking Pipeline

**Priority:** Medium | **Effort:** S | **Status:** Single reranker only

The `RefinePipeline` (`refine/pipeline.py`) executes a fixed sequence: quality filter → hash dedup → semantic dedup → **single rerank** → top-N cut. Only one reranker is instantiated per call — Cohere, CrossEncoder, or LLM — selected via `RefineConfig.rerank_provider`. The three rerankers have very different characteristics:

| Reranker | Speed | Quality | Cost |
|----------|-------|---------|------|
| **CrossEncoder** (local) | ~50ms for 20 chunks | Good | Free |
| **Cohere Rerank** (API) | ~200ms for 20 chunks | Very good | $0.002/search |
| **LLM Reranker** | ~2s for 20 chunks | Best | $0.01-0.05/search |

**The problem:** These rerankers are complementary, not interchangeable. A multi-stage pipeline — fast/cheap first to narrow candidates, then slow/expensive for final ranking — gives better quality at lower cost than any single reranker.

**What's needed:**

| Component | Description | Impact |
|-----------|-------------|--------|
| **Reranker chaining** | Run multiple rerankers in sequence, each narrowing the candidate set | High — best quality/cost trade-off |
| **Cascade configuration** | Define a chain: e.g., CrossEncoder (top 15) → Cohere (top 5) | Medium — gives operators control over quality vs. latency |
| **Score normalization** | Normalize scores across rerankers to a common [0, 1] scale for consistent thresholding | Medium — enables meaningful cross-reranker score comparisons |
| **Adaptive reranking** | Skip expensive reranker if first-stage scores are confidently high | Low — optimization, not essential |

**Industry reference:** Cohere's documentation recommends a two-stage pipeline (BM25/vector → rerank). Vespa and Elasticsearch both support multi-phase ranking. In practice, a CrossEncoder → API reranker cascade reduces API costs by 60-70% while maintaining quality.

**Implementation notes:**
- **Minimal change**: Modify `RefinePipeline.refine()` to accept a list of reranker configs instead of a single one. Iterate through the list, each reranker receives the output of the previous.
- **Config**: Change `OPIKO_REFINE_RERANK_PROVIDER` from a single string to a comma-separated list: `cross_encoder,cohere`. Add `OPIKO_REFINE_RERANK_CASCADE_TOP_N` as a comma-separated list: `15,5` (top-N after each stage).
- **Score normalization**: Each `BaseReranker` already returns scores — add a `normalize_scores()` method to `BaseReranker` that maps to [0, 1]. CrossEncoder already does this (sigmoid). Cohere returns raw relevance scores. LLM returns 0-1 by prompt design.
- **Existing code to reuse**: `RerankerFactory.get_reranker()` already handles per-provider instantiation. Just call it multiple times.
- **Backward compatible**: A single-provider config works exactly as before (single-element chain).

---

#### A10. Intelligent Chunk Merging

**Priority:** Medium | **Effort:** S | **Status:** Not implemented

`SemanticDedup` (`refine/filters/dedup.py:30-80`) removes near-duplicate chunks (cosine similarity >= 0.95) using a greedy algorithm — it keeps the higher-scored chunk and drops the other. But it doesn't handle a common scenario: **overlapping adjacent chunks from the same document** that both match a query.

**The problem:**

```
Document: "Introduction to OAuth 2.0..."

Chunk 3: "...OAuth 2.0 defines four grant types. The authorization code grant..."
Chunk 4: "...The authorization code grant is used for server-side apps. The implicit grant..."
Chunk 5: "...The implicit grant is used for SPAs. The client credentials grant..."

Query: "What are the OAuth 2.0 grant types?"
→ Vector search returns chunks 3, 4, 5 (all relevant, overlapping content)
→ SemanticDedup: similarity < 0.95 → keeps all three
→ User gets 3 overlapping fragments instead of one coherent section
```

**What's needed:**

| Component | Description | Impact |
|-----------|-------------|--------|
| **Adjacent chunk detection** | Identify chunks from the same document with consecutive `chunk_index` values in the result set | High — prerequisite for merging |
| **Content merging** | Merge adjacent chunks into a single result, deduplicating overlapping text (from chunk overlap tokens) | High — produces coherent, non-redundant results |
| **Score aggregation** | Merged chunk score = max or mean of constituent scores | Low — bookkeeping |
| **Merge limit** | Cap merges at N adjacent chunks (e.g., 3) to prevent returning entire documents | Medium — prevents unbounded context |

**Industry reference:** LlamaIndex's `SentenceWindowNodeParser` returns surrounding sentences with each match. Cohere's rerank documentation recommends merging adjacent passages. This is the retrieval-side complement to parent-child chunking (A7).

**Implementation notes:**
- **New filter**: Add `AdjacentMerger` as a refine filter step, placed after dedup and before reranking. Operates on `list[EnrichedResult]`.
- **Algorithm**: Group results by `document_id`, sort by `chunk_index`, identify consecutive runs, merge content (strip overlap using `chunk_overlap` config value), take max score.
- **Data available**: `EnrichedResult` already has `document_id`, `chunk_index`, and `content` — everything needed for merge detection.
- **Overlap stripping**: OpiKo's chunking uses configurable overlap (default 50 tokens). When merging chunk N and N+1, strip the first `chunk_overlap` tokens from chunk N+1 to avoid duplication.
- Config: `OPIKO_REFINE_MERGE_ADJACENT_ENABLED` (bool), `OPIKO_REFINE_MERGE_MAX_CHUNKS` (int, default 3).
- **Existing code to reuse**: Fits naturally into `RefinePipeline` as a step between dedup and reranking. Same interface as `HashDedup`/`SemanticDedup` — takes and returns `list[EnrichedResult]`.

---

#### A11. Collection-Aware Query Routing

**Priority:** Low | **Effort:** S | **Status:** Not implemented

Collections in OpiKo are a logical namespace for documents. They're set manually at ingest time (`--collection legal_docs`) and filtered manually at search time (`--collection legal_docs` or `OPIKO_RETRIEVE_COLLECTION`). There is no automatic routing — if a user doesn't specify a collection, OpiKo searches all collections.

**The problem:**

| Scenario | What happens now | What should happen |
|----------|------------------|-------------------|
| 3 collections: `legal_docs`, `engineering_wiki`, `hr_policies` | Query "What's the PTO policy?" searches all three | Automatically route to `hr_policies` based on query content |
| 10 collections with 100K+ docs each | Every search scans all collections via Qdrant payload filter | Route to 1-2 relevant collections, reducing search space |
| Agent asks "Find the API rate limit docs" | Searches everything, returns noise from non-engineering collections | Routes to `engineering_wiki` only |

**What's needed:**

| Component | Description | Impact |
|-----------|-------------|--------|
| **Collection registry** | Maintain a description/summary for each collection (stored in PG or config) | Medium — prerequisite for routing |
| **LLM-based routing** | Given query + collection descriptions, select the most relevant collection(s) | Medium — accurate but adds latency |
| **Embedding-based routing** | Embed collection descriptions, compare cosine similarity with query embedding | High — fast, reuses existing embedding infrastructure |
| **Multi-collection search** | Route to top-K collections, search each, merge results via RRF | Medium — covers ambiguous queries |

**Industry reference:** LlamaIndex's `RouterQueryEngine` and LangChain's `MultiRetrievalQAChain` both implement collection/index routing. Qdrant's documentation recommends using separate collections for distinct content types. Routing reduces latency linearly with the number of skipped collections.

**Implementation notes:**
- **Fits into the `route` module** — this is a specific case of query routing (A2). If A2 is implemented, collection-aware routing is a strategy within it.
- **Collection registry**: New PG table or extend `document_metadata` in Mongo with per-collection summaries. Alternatively, a simple YAML config file alongside source profiles.
- **Embedding-based routing**: At collection creation/update, embed the collection description. At query time, compute cosine similarity between query embedding and collection embeddings. Route to collections above a threshold.
- **Existing code to reuse**: `SearchEngine` already resolves collection from query/config. `SearchQuery.collection` accepts a string — extend to accept a list for multi-collection search. `EmbeddingFactory` can embed collection descriptions.
- Config: `OPIKO_ROUTE_COLLECTION_ENABLED` (bool), `OPIKO_ROUTE_COLLECTION_METHOD` (embedding | llm), `OPIKO_ROUTE_COLLECTION_THRESHOLD` (float, default 0.7), `OPIKO_ROUTE_COLLECTION_TOP_K` (int, default 2).
- **Dependency**: Benefits from A2 (Query Routing) being implemented first — collection routing becomes one routing strategy among many.

---

## Summary

| # | Item | Priority | Effort | Builds On |
|---|------|----------|--------|-----------|
| A6 | Contextual Chunking | High | M | `ChonkieChunker`, enrichment summaries |
| A7 | Parent-Child Retrieval | High | S | `parent_id` FK (schema ready), `PgChunkRepo` |
| A8 | Metadata-Aware Retrieval | High | M | `MongoEnrichmentRepo`, `FilterBuilder`, `RefinePipeline` |
| A9 | Multi-Stage Reranking | Medium | S | `RerankerFactory`, `RefinePipeline` |
| A10 | Intelligent Chunk Merging | Medium | S | `SemanticDedup` pattern, `EnrichedResult` fields |
| A11 | Collection-Aware Routing | Low | S | `route` module (A2), `SearchEngine` collection resolution |

### Recommended Implementation Order

```
A7 (Parent-Child)     ← Schema ready, smallest effort, highest standalone impact
    ↓
A6 (Contextual Chunking) ← Complements A7, improves embedding quality
    ↓
A8 (Metadata-Aware Retrieval) ← Leverages existing enrichments
    ↓
A10 (Chunk Merging) ← Small effort, improves result quality
    ↓
A9 (Multi-Stage Reranking) ← Builds on A8's boosting signals
    ↓
A11 (Collection Routing) ← Depends on A2 (Query Routing)
```
