# OpiKo Production Gap Analysis & Strategic Roadmap

> **Document Type:** Strategic roadmap + technical gap analysis + stakeholder briefing
> **Date:** 2026-03-21
> **Version:** 1.0
> **Status:** Draft for review

---

## Executive Summary

**OpiKo** is a modular retrieval-augmented generation (RAG) system with a tri-store architecture (PostgreSQL + MongoDB + Qdrant). It currently delivers solid document ingestion, semantic search, result refinement, and evaluation capabilities across ~13,300 lines of production code with ~9,600 lines of tests.

**However, OpiKo is not production-ready.** Critical gaps exist in security, protocol support, infrastructure, observability, and core retrieval intelligence. This document catalogs every gap, provides technical context with industry references, prioritizes by impact, and presents a phased roadmap.

### Strategic Repositioning

OpiKo's future is not as "another RAG system that generates answers." With the rise of AI agent ecosystems (Claude, GPT, Gemini, custom agents), OpiKo should position as:

> **An intelligent knowledge retrieval platform for AI agents** — providing best-in-class document ingestion, intelligent retrieval, and context delivery via standard protocols (MCP, A2A), so that any AI agent can use OpiKo as its knowledge backend.

This means:
- **OpiKo retrieves context; agents generate responses**
- **MCP and A2A are first-class integration paths**, not afterthoughts
- **Open-core model**: self-hosted open-source core + optional managed cloud offering
- The `generate` module stays as an LLM abstraction layer for internal use (reranking, enrichment, evaluation) — not for end-user response generation

### What's at Stake

| Metric | Current | Target |
|--------|---------|--------|
| API Authentication | None (public) | API keys + JWT + OAuth |
| Protocol Support | REST only | REST + MCP + A2A |
| Pre-retrieval Intelligence | None | Query routing, transformation, expansion |
| Search Modes | Dense vector only | Hybrid (dense + sparse + RRF) |
| Caching | None | Semantic cache + query cache |
| Deployment | Local dev only | Docker + K8s + managed cloud |
| Observability | Logs only | Metrics + traces + alerts + dashboards |
| Multi-tenancy | None | Full tenant isolation |
| Guardrails | None | Input/output safety layers |

---

## 1. Current State Assessment

### What Works Well

OpiKo has a **strong foundation**. The architecture is clean, async-first, and well-abstracted:

| Strength | Details |
|----------|---------|
| **Tri-store architecture** | PG (source of truth) + Mongo (flexible metadata) + Qdrant (vectors) with transactional coordination |
| **Ingest pipeline** | Streaming async pipeline: load → chunk → store → embed → enrich, with retry, error tracking, batch jobs |
| **Retrieve pipeline** | Embed query → parallel filter (PG+Mongo) → vector search → hydrate → log, with short-circuit optimization |
| **Refine pipeline** | Dedup (hash + semantic) → quality filter → rerank (Cohere/CrossEncoder/LLM) |
| **Evaluate pipeline** | RAGAS metrics + citation accuracy → feedback routing → eval logging |
| **API layer** | 20+ FastAPI endpoints with OpenAPI docs, dependency injection, request correlation |
| **Configuration** | 50+ env vars via Pydantic Settings v2, source profiles (YAML), encrypted credential storage |
| **Testing** | 523 tests across 62 files, 65%+ coverage, unit + integration layers |
| **Code quality** | Type-checked (mypy strict), linted (ruff), CI pipeline (GitHub Actions) |

### Module Maturity Matrix

| Module | Code | Tests | Integration | Production-Ready |
|--------|------|-------|-------------|------------------|
| `ingest` | Complete | High | Tested | Yes (with security gaps) |
| `retrieve` | Complete | High | Tested | Yes (with security gaps) |
| `refine` | Complete | Unit only | Not tested | Needs integration tests |
| `evaluate` | Complete | Unit only | Not tested | Needs integration tests |
| `generate/llm` | Complete | Basic | Not tested | Yes (LLM abstraction only) |
| `api` | Complete | Unit only | Not tested | Needs auth + rate limiting |
| `shared` | Complete | Unit only | Not tested | Yes |
| `route` | Empty stub | None | N/A | Not started |
| `pre_retrieve` | Empty stub | None | N/A | Not started |

### Architecture Diagram (Current)

```
                    ┌─────────────┐
                    │  REST API   │  ← No auth, no rate limit
                    │  (FastAPI)  │
                    └──────┬──────┘
                           │
          ┌────────────────┼────────────────┐
          ▼                ▼                ▼
    ┌──────────┐    ┌───────────┐    ┌───────────┐
    │  Ingest  │    │ Retrieve  │    │ Evaluate  │
    │ Pipeline │    │  Engine   │    │  Engine   │
    └────┬─────┘    └─────┬─────┘    └───────────┘
         │                │
         │          ┌─────┴─────┐
         │          │  Refine   │
         │          │  Pipeline │
         │          └───────────┘
         │
    ┌────┴──────────────────────────────┐
    │        Tri-Store Layer            │
    │  ┌────────┐ ┌───────┐ ┌───────┐  │
    │  │   PG   │ │ Mongo │ │Qdrant │  │
    │  └────────┘ └───────┘ └───────┘  │
    └───────────────────────────────────┘
```

---

## 2. Gap Analysis

### Category A: Core RAG Intelligence

These gaps affect the quality and capability of OpiKo's retrieval.

---

#### A1. Pre-Retrieval Module (Query Intelligence)

**Priority:** Critical | **Effort:** L | **Status:** Empty stub

The `pre_retrieve` module is empty. Modern production RAG systems use pre-retrieval to dramatically improve retrieval quality. Without it, OpiKo passes raw user queries directly to embedding + vector search, missing:

**What's needed:**

| Component | Description | Impact |
|-----------|-------------|--------|
| **Query Transformation** | Rewrite ambiguous/conversational queries into retrieval-optimized form | High — raw queries often don't match document language |
| **HyDE (Hypothetical Document Embeddings)** | Generate a hypothetical answer, embed that instead of the query | High — bridges the query-document semantic gap |
| **Multi-Query Expansion** | Generate 3-5 query variations, search each, merge results | High — captures different facets of the intent |
| **Step-Back Prompting** | Abstract the query to a broader concept before retrieval | Medium — helps with specific/narrow queries |
| **Sub-Question Decomposition** | Break complex queries into atomic sub-questions, search each | Medium — essential for multi-hop reasoning |
| **Query Classification** | Detect query type (factual, analytical, comparative, etc.) | Medium — enables strategy routing |

**Industry reference:** Advanced RAG patterns documented by LlamaIndex, LangChain, and academic papers (RAG-Fusion, Self-RAG, CRAG). HyDE alone can improve retrieval recall by 20-40% on ambiguous queries.

**Implementation notes:**
- Uses the existing `generate/llm` module for query transformation (LiteLLM)
- Each transformer implements a `BaseQueryTransformer` interface
- Pipeline: `raw_query → classify → transform → [expand] → list[SearchQuery]`
- Config-driven: enable/disable each transformation via `OPIKO_PRE_RETRIEVE_*` settings

---

#### A2. Query Routing Module

**Priority:** High | **Effort:** M | **Status:** Empty stub

The `route` module is empty. Query routing decides *how* to retrieve based on query characteristics:

| Strategy | When | Example |
|----------|------|---------|
| **Vector search** | Semantic/conceptual queries | "What's our refund policy?" |
| **Keyword/BM25** | Exact term/entity queries | "Error code ERR-4523" |
| **Hybrid** | General queries | Most queries benefit |
| **SQL/structured** | Data lookups | "How many documents in collection X?" |
| **Skip retrieval** | Conversational/meta | "Thank you" / "What can you do?" |

**Implementation notes:**
- LLM-based classifier using existing `generate/llm` module
- Rule-based fallback (regex patterns for known query types)
- Returns a `RouteDecision` with strategy, confidence, and reasoning
- Feeds into the retrieve module's `SearchQuery.strategy` field

---

#### A3. Hybrid Search (BM25 + Dense + RRF)

**Priority:** Critical | **Effort:** M | **Status:** Not implemented

OpiKo currently only supports **dense vector search** via Qdrant. Production RAG systems use **hybrid search** combining:

1. **Dense retrieval** (semantic understanding) — what OpiKo has
2. **Sparse retrieval / BM25** (exact keyword matching) — missing
3. **Reciprocal Rank Fusion (RRF)** to merge results — missing

**Why this matters:** Dense-only search fails on:
- Exact entity names, error codes, product IDs
- Rare/technical terms not well-represented in embeddings
- Queries where keyword match is the intent

**Options:**
- **Qdrant native hybrid** — Qdrant supports sparse vectors (SPLADE) alongside dense. Least new infrastructure.
- **External BM25** — Elasticsearch/OpenSearch for keyword search, merge with Qdrant results via RRF
- **PostgreSQL full-text** — Use PG's `tsvector` for basic keyword search (already have PG)

**Recommended:** Start with Qdrant's native sparse vectors (SPLADE) for zero new infrastructure, with PG full-text as a fallback for exact match.

---

#### A4. Context Compression

**Priority:** Medium | **Effort:** S | **Status:** Stubbed in refine config

The refine module has `compress_enabled`, `compress_provider`, and `compress_model` in config, but no implementation. Context compression reduces token count sent to agents by extracting only relevant sentences from retrieved chunks.

**Implementation notes:**
- LLM-based extraction: send chunk + query, get relevant sentences
- Reduces token usage by 40-60% while preserving answer quality
- Uses existing `generate/llm` module
- Config already exists — just needs the compressor implementation

---

#### A5. Agentic RAG Patterns

**Priority:** Medium | **Effort:** L | **Status:** Not implemented

Beyond single-shot retrieve → refine, modern RAG includes:

| Pattern | Description |
|---------|-------------|
| **Corrective RAG (CRAG)** | If initial retrieval scores low, trigger web search or alternative sources |
| **Self-RAG** | LLM evaluates its own retrieval before generating, can re-retrieve |
| **Adaptive RAG** | Dynamically choose retrieval strategy based on query complexity |
| **Iterative RAG** | Multi-turn retrieval where each round refines the search |

**Note:** These patterns become more natural when OpiKo is called by agents via MCP — the agent itself can implement iterative retrieval by calling OpiKo's search tool multiple times with refined queries.

---

### Category B: Protocol & Integration

These gaps affect how OpiKo connects to the AI agent ecosystem.

---

#### B1. MCP Server (Model Context Protocol)

**Priority:** Critical | **Effort:** M | **Status:** Not implemented

MCP is the **de facto standard** for connecting AI agents to external tools and data. Created by Anthropic (Nov 2024), now under the Linux Foundation. Adopted by OpenAI, Google, Microsoft. 97M+ monthly package downloads.

**What MCP provides:**
- **Tools** (model-controlled): Functions the LLM can invoke
- **Resources** (app-controlled): Read-only data exposed by URI
- **Prompts** (user-controlled): Reusable message templates

**OpiKo as an MCP Server would expose:**

**Tools:**
| Tool | Description | Maps to |
|------|-------------|---------|
| `search` | Semantic search with filters | `POST /retrieve/search` |
| `ingest_documents` | Ingest documents from path/URL | `POST /ingest/run` |
| `ingest_status` | Check ingest job status | `GET /ingest/jobs/{id}` |
| `list_documents` | List ingested documents | `GET /ingest/documents` |
| `list_collections` | List available collections | New endpoint needed |
| `evaluate` | Run evaluation on Q&A pair | `POST /evaluate/run` |
| `health` | Check system health | `GET /health` |

**Resources:**
| URI | Description |
|-----|-------------|
| `opiko://collections` | List all collections |
| `opiko://collections/{name}` | Collection details + stats |
| `opiko://documents/{id}` | Document with chunks |
| `opiko://health` | System health status |

**Prompts:**
| Prompt | Description |
|--------|-------------|
| `research_topic` | Multi-step research workflow template |
| `evaluate_answer` | Evaluation workflow template |

**Implementation approach:**
- Use `fastmcp` library (v3.0+) or `mcp` SDK's built-in `FastMCP`
- Wrap existing OpiKo services (SearchEngine, IngestPipeline) with `@mcp.tool()` decorators
- Run as a separate process or mount alongside FastAPI
- Transport: streamable HTTP (for remote access) + stdio (for local Claude Code integration)

**Reference implementations:**
- `rag-mcp-server` (PyPI) — 5 tools for KB operations
- `kb-mcp-server` (GitHub) — txtai-powered semantic search
- NVIDIA RAG MCP Server — 11 tools including generate, search, upload

---

#### B2. A2A Protocol (Agent-to-Agent)

**Priority:** High | **Effort:** M | **Status:** Not implemented

A2A is Google's open protocol (April 2025) for inter-agent communication. Under Linux Foundation with 150+ partner organizations. While MCP connects agents to tools (vertical), A2A enables agents to collaborate with each other (horizontal).

**Why A2A matters for OpiKo:**
- An orchestrating agent can discover OpiKo's capabilities and delegate knowledge tasks
- OpiKo can participate in multi-agent workflows (research → retrieve → analyze → report)
- Enterprise environments increasingly require A2A for agent interoperability

**OpiKo's A2A Agent Card (`/.well-known/agent.json`):**

```json
{
  "name": "OpiKo Knowledge Platform",
  "description": "Intelligent document retrieval and knowledge management",
  "version": "1.0",
  "capabilities": {
    "streaming": true,
    "pushNotifications": false
  },
  "skills": [
    {
      "id": "semantic_search",
      "name": "Semantic Search",
      "description": "Search documents using natural language queries with advanced filtering"
    },
    {
      "id": "document_ingestion",
      "name": "Document Ingestion",
      "description": "Ingest documents from files, URLs, or cloud storage"
    },
    {
      "id": "collection_management",
      "name": "Collection Management",
      "description": "Manage document collections and metadata"
    }
  ],
  "defaultInputModes": ["text/plain", "application/json"],
  "defaultOutputModes": ["application/json"]
}
```

**Implementation:** Add A2A endpoints to existing FastAPI app using JSON-RPC 2.0 + SSE for streaming.

---

#### B3. Streaming & Server-Sent Events (SSE)

**Priority:** High | **Effort:** S | **Status:** Not implemented

No streaming support exists. For agent integration:
- **Search results** should stream as they're hydrated
- **Ingest progress** should stream status updates
- **MCP and A2A** both use SSE as a transport mechanism

**Implementation:** FastAPI's `StreamingResponse` + SSE for real-time updates. This is a prerequisite for both MCP (streamable HTTP transport) and A2A (task streaming).

---

#### B4. API Versioning

**Priority:** Medium | **Effort:** S | **Status:** Not implemented

Current routes: `/ingest/run`, `/retrieve/search`. No version prefix.

**Needed:** `/v1/ingest/run`, `/v1/retrieve/search` — enables non-breaking evolution.

**Implementation:** FastAPI router prefix + version-specific routers. Low effort, high value for API stability.

---

#### B5. Webhook Support for Async Operations

**Priority:** Low | **Effort:** S | **Status:** Not implemented

Long-running operations (ingest, batch eval) currently require polling. Webhooks let clients register a callback URL and receive a POST when jobs complete.

---

### Category C: Security & Access Control

These are **blocking gaps** for any production deployment.

---

#### C1. API Authentication

**Priority:** Critical (Blocker) | **Effort:** M | **Status:** Not implemented

**All OpiKo endpoints are currently public.** No authentication of any kind.

**What's needed (layered approach):**

| Layer | Mechanism | Use Case |
|-------|-----------|----------|
| **API Keys** | `X-API-Key` header | Service-to-service, MCP clients |
| **JWT Bearer** | `Authorization: Bearer <token>` | Web apps, user-facing clients |
| **OAuth 2.0** | Authorization code flow | Third-party integrations |
| **MCP Auth** | OAuth 2.1 (per MCP spec) | MCP client authentication |

**Implementation notes:**
- FastAPI dependency injection: `Depends(get_current_user)`
- API key storage in existing `credentials` table (already has encryption)
- JWT with short-lived access tokens (15min) + refresh tokens (7 days)
- Rate limit by API key / tenant

---

#### C2. Authorization (RBAC)

**Priority:** Critical (Blocker) | **Effort:** M | **Status:** Not implemented

No role-based access control. Needed for multi-tenancy and data isolation:

| Role | Permissions |
|------|-------------|
| **Admin** | All operations, manage users/keys, reset stores |
| **Operator** | Ingest, manage documents, view jobs |
| **Reader** | Search, view documents, view history |
| **Agent** | Search, list collections (scoped to assigned collections) |

**Implementation:** Permission decorators on routes, role stored with API key/user.

---

#### C3. Rate Limiting

**Priority:** Critical (Blocker) | **Effort:** S | **Status:** Not implemented

No protection against abuse. One bad actor can overwhelm the system.

**What's needed:**
- Per-key rate limits (requests/minute)
- Per-endpoint limits (search vs ingest)
- Token-based limits for LLM-consuming endpoints (enrichment, evaluation)
- Response headers: `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `Retry-After`

**Implementation:** `slowapi` or `fastapi-limiter` with Redis backend. For self-hosted without Redis, in-memory token bucket as fallback.

---

#### C4. CORS Hardening

**Priority:** High | **Effort:** XS | **Status:** Misconfigured

Current: `allow_origins=["*"]` + `allow_credentials=True`. This is a security vulnerability.

**Fix:** Configure allowed origins from env var `OPIKO_CORS_ORIGINS`, default to empty (deny all cross-origin) in production.

---

#### C5. Input Validation & Size Limits

**Priority:** High | **Effort:** S | **Status:** Partial

Pydantic validates structure but:
- No file upload size limits
- No request body size limits
- No query length limits
- No pagination max enforcement

**Fix:** Middleware for body size limits + per-field validators.

---

#### C6. Security Headers & HTTPS

**Priority:** High | **Effort:** XS | **Status:** Not implemented

Missing: HSTS, CSP, X-Content-Type-Options, X-Frame-Options, Referrer-Policy.

**Fix:** `starlette-secure-headers` middleware or manual header injection.

---

### Category D: Infrastructure & Deployment

---

#### D1. Application Dockerfile

**Priority:** Critical (Blocker) | **Effort:** S | **Status:** Not implemented

OpiKo has Docker Compose for services (PG, Mongo, Qdrant, Garage) but **no Dockerfile for the app itself**. Cannot containerize or deploy.

**What's needed:**
- Multi-stage build (builder + runtime)
- Non-root user
- Health check built-in
- Configurable via env vars (already supported)

---

#### D2. Container Orchestration (Kubernetes)

**Priority:** High | **Effort:** M | **Status:** Not implemented

For managed cloud offering:
- Helm chart with configurable values
- Deployments for API, workers (ingest, embed, enrich)
- StatefulSets or external managed services for PG, Mongo, Qdrant
- HPA (Horizontal Pod Autoscaler) based on request rate
- Ingress with TLS termination

For self-hosted:
- `docker-compose.production.yml` with the app service included
- Documentation for running on a single VM

---

#### D3. CI/CD Deployment Pipeline

**Priority:** High | **Effort:** M | **Status:** Partial

Current CI (`.github/workflows/ci.yml`): lint → typecheck → unit tests. **No deployment.**

**What's needed:**
- Build → push container image to registry
- Deploy to staging → run integration tests → deploy to production
- Database migration step (Alembic) in deployment
- Rollback strategy
- Environment-specific configs (dev/staging/prod)

---

#### D4. Reverse Proxy / Load Balancer

**Priority:** Medium | **Effort:** S | **Status:** Not implemented

Uvicorn runs directly. Production needs:
- nginx/Traefik/Caddy in front
- TLS termination
- Request buffering
- Connection limits

---

#### D5. High Availability & Replication

**Priority:** Medium (High for SaaS) | **Effort:** L | **Status:** Not implemented

All stores run as single instances. For production:
- PG: primary-replica setup or managed (RDS, Cloud SQL)
- Mongo: replica set or managed (Atlas)
- Qdrant: distributed mode (built-in clustering)
- App: multiple replicas behind load balancer

---

### Category E: Observability & Operations

---

#### E1. Prometheus Metrics

**Priority:** High | **Effort:** M | **Status:** Not implemented

No `/metrics` endpoint. Need:

| Metric Type | Examples |
|-------------|---------|
| **RED** (request) | Request rate, error rate, duration per endpoint |
| **USE** (resource) | PG pool utilization, Qdrant latency, Mongo connections |
| **Business** | Documents ingested/day, searches/day, avg retrieval latency, cache hit rate |
| **RAG-specific** | Embedding latency, rerank latency, avg chunks per search, avg relevance score |

**Implementation:** `prometheus-fastapi-instrumentator` + custom metrics.

---

#### E2. Alerting

**Priority:** High | **Effort:** S | **Status:** Not implemented

No alert rules. Need alerts for:
- API error rate > 5%
- P99 latency > 2s
- PG/Mongo/Qdrant connection failures
- Ingest job failure rate spikes
- Disk usage > 80%

---

#### E3. Log Aggregation

**Priority:** Medium | **Effort:** S | **Status:** Not implemented

Loguru outputs to stdout/files. Production needs centralized logging:
- ELK stack, Loki+Grafana, or Datadog
- Structured JSON logs (already supported) piped to aggregator
- Log retention policies

---

#### E4. Dashboards

**Priority:** Medium | **Effort:** M | **Status:** Not implemented

No operational dashboards. Need:
- System overview (health, request rates, error rates)
- Ingest pipeline (throughput, failure rates, queue depth)
- Search performance (latency distribution, relevance scores)
- Resource utilization (DB connections, memory, CPU)

---

### Category F: Quality, Safety & Caching

---

#### F1. Guardrails (Input/Output Safety)

**Priority:** Critical | **Effort:** M | **Status:** Not implemented

No safety layers. As a knowledge platform for agents, OpiKo must prevent:

| Layer | Purpose | Implementation |
|-------|---------|----------------|
| **Input guardrails** | Block prompt injection, toxic queries, PII in queries | LLM-based classifier or rule-based |
| **Data integrity** | Prevent poisoned/malicious documents from being ingested | Content scanning, format validation |
| **Output guardrails** | Redact PII from results, enforce content policies | Post-retrieval filtering |

**Why critical for agent ecosystem:** If OpiKo serves as a knowledge backend, poisoned documents could manipulate agent behavior (indirect prompt injection via retrieval).

---

#### F2. Semantic Caching

**Priority:** High | **Effort:** M | **Status:** Not implemented

No caching of any kind. Identical or similar queries re-embed and re-search every time.

**What's needed:**
- **Query embedding cache** — Store embeddings for recent queries (avoid re-embedding)
- **Semantic result cache** — If a new query is >0.92 cosine similar to a cached query, return cached results
- **Document cache** — Cache hydrated chunks to avoid DB round-trips

**Impact:** 3-5x latency reduction for repeated/similar queries. Critical for agent workflows that often ask similar questions.

**Implementation:** Redis with vector similarity (Redis Stack) or in-memory LRU + cosine check.

---

#### F3. Continuous Evaluation Loop

**Priority:** Medium | **Effort:** M | **Status:** Partial (auto-eval stubbed)

`evaluate/auto.py` exists as a stub. Need:
- Automatic evaluation sampling on production queries
- Quality score trending over time
- Automated alerts when quality degrades
- A/B testing for retrieval strategy changes

---

#### F4. Performance Benchmarks & Load Testing

**Priority:** Medium | **Effort:** S | **Status:** Not implemented

No benchmarks exist. Need:
- Baseline latency numbers (P50, P95, P99) for search at various scales
- Throughput limits (searches/sec, ingests/sec)
- Load test scripts (locust or k6)
- Scaling recommendations based on data volume

---

### Category G: Multi-Tenancy & Data Management

---

#### G1. Multi-Tenancy

**Priority:** High (Critical for SaaS) | **Effort:** L | **Status:** Not implemented

No tenant isolation. For managed cloud offering:

| Approach | Isolation | Complexity | Cost |
|----------|-----------|------------|------|
| **Shared DB, tenant column** | Low (logical) | Low | Low |
| **Schema per tenant** | Medium | Medium | Medium |
| **DB per tenant** | High (physical) | High | High |

**Recommended:** Start with shared DB + tenant column (OpiKo already has `collection` which could map to tenant). Add row-level security in PG.

**Implementation touches:**
- Add `tenant_id` to documents, chunks, jobs, search_logs, eval_logs
- API key → tenant mapping
- Query scoping: all queries filtered by tenant
- Qdrant: filter by tenant in payload

---

#### G2. Backup & Disaster Recovery

**Priority:** High | **Effort:** M | **Status:** Not implemented

No backup procedures. Need:
- Automated PG backups (pg_dump or WAL archiving)
- MongoDB backups (mongodump or oplog-based)
- Qdrant snapshots (built-in snapshot API)
- Backup storage (S3/Garage — already available!)
- Restore procedures documented and tested
- RPO/RTO targets defined

---

#### G3. Data Lifecycle Management

**Priority:** Medium | **Effort:** S | **Status:** Not implemented

No data retention policies. Need:
- TTL for search logs, eval logs
- Document archival workflow (move to cold storage after N days)
- GDPR compliance (right to delete, data export)
- Storage usage tracking per collection/tenant

---

## 3. Architecture Vision (Target State)

```
                          ┌──────────────────────────┐
                          │     Protocol Layer        │
                          │  ┌─────┐ ┌─────┐ ┌────┐  │
                          │  │ MCP │ │ A2A │ │REST│  │
                          │  └──┬──┘ └──┬──┘ └─┬──┘  │
                          └─────┼───────┼──────┼─────┘
                                │       │      │
                          ┌─────┴───────┴──────┴─────┐
                          │    Auth + Rate Limiting    │
                          │    Guardrails (Input)      │
                          └────────────┬───────────────┘
                                       │
              ┌────────────────────────┼────────────────────────┐
              ▼                        ▼                        ▼
     ┌────────────────┐      ┌─────────────────┐      ┌────────────────┐
     │   Pre-Retrieve  │      │     Ingest      │      │   Evaluate     │
     │ ┌──────────────┐│      │    Pipeline     │      │    Engine      │
     │ │Query Classify ││      └────────┬────────┘      └────────────────┘
     │ │Query Transform││               │
     │ │Query Expand   ││               │
     │ └──────┬───────┘│               │
     └────────┼────────┘               │
              ▼                        │
     ┌────────────────┐               │
     │     Route      │               │
     │ ┌────────────┐ │               │
     │ │  Strategy   │ │               │
     │ │  Selector   │ │               │
     │ └──────┬─────┘ │               │
     └────────┼───────┘               │
              ▼                        │
     ┌────────────────┐               │
     │    Retrieve     │               │
     │ ┌────────────┐ │               │
     │ │Hybrid Search│ │               │
     │ │Dense+Sparse │ │               │
     │ │  + RRF      │ │               │
     │ └──────┬─────┘ │               │
     └────────┼───────┘               │
              ▼                        │
     ┌────────────────┐               │
     │     Refine      │               │
     │ ┌────────────┐ │               │
     │ │Dedup+Rerank│ │               │
     │ │+ Compress  │ │               │
     │ └──────┬─────┘ │               │
     └────────┼───────┘               │
              ▼                        │
     ┌────────────────┐               │
     │   Guardrails    │               │
     │   (Output)      │               │
     └────────┬───────┘               │
              ▼                        ▼
     ┌──────────────────────────────────────────┐
     │  Semantic Cache + Tri-Store Layer         │
     │  ┌───────┐ ┌───────┐ ┌──────┐ ┌───────┐ │
     │  │  PG   │ │ Mongo │ │Qdrant│ │ Redis │ │
     │  └───────┘ └───────┘ └──────┘ └───────┘ │
     └──────────────────────────────────────────┘
```

---

## 4. Prioritized Roadmap

### Phase 0: Security Foundation (Blockers)
*Must be done before any production deployment*

| # | Item | Effort | Priority |
|---|------|--------|----------|
| 0.1 | API Authentication (API keys + JWT) | M | Critical |
| 0.2 | Rate Limiting | S | Critical |
| 0.3 | CORS Hardening | XS | Critical |
| 0.4 | Security Headers | XS | Critical |
| 0.5 | Input Size Limits | S | Critical |
| 0.6 | Application Dockerfile | S | Critical |

**Total Phase 0:** ~M-L effort

---

### Phase 1: Protocol Layer (AI Agent Integration)
*Enables OpiKo to be used by AI agents — the core value proposition*

| # | Item | Effort | Priority |
|---|------|--------|----------|
| 1.1 | MCP Server (tools + resources + prompts) | M | Critical |
| 1.2 | SSE / Streaming support | S | High |
| 1.3 | API Versioning (`/v1/` prefix) | S | Medium |
| 1.4 | A2A Agent Card + task endpoints | M | High |

**Total Phase 1:** ~L effort

---

### Phase 2: Retrieval Intelligence
*Makes OpiKo's retrieval significantly better*

| # | Item | Effort | Priority |
|---|------|--------|----------|
| 2.1 | Pre-Retrieve: Query Transformation | M | Critical |
| 2.2 | Pre-Retrieve: Multi-Query Expansion | S | High |
| 2.3 | Pre-Retrieve: HyDE | S | High |
| 2.4 | Route: Query Classification + Strategy Selection | M | High |
| 2.5 | Hybrid Search (sparse vectors in Qdrant) | M | Critical |
| 2.6 | Context Compression (refine module) | S | Medium |

**Total Phase 2:** ~L-XL effort

---

### Phase 3: Production Infrastructure
*Makes OpiKo deployable and operable*

| # | Item | Effort | Priority |
|---|------|--------|----------|
| 3.1 | Prometheus Metrics + `/metrics` endpoint | M | High |
| 3.2 | Alerting rules | S | High |
| 3.3 | CI/CD deployment pipeline | M | High |
| 3.4 | Docker Compose production config | S | High |
| 3.5 | Kubernetes Helm chart | M | Medium |
| 3.6 | Backup & restore procedures | M | High |
| 3.7 | Log aggregation setup | S | Medium |
| 3.8 | Operational dashboards | M | Medium |

**Total Phase 3:** ~XL effort

---

### Phase 4: Quality & Performance
*Makes OpiKo reliable and fast*

| # | Item | Effort | Priority |
|---|------|--------|----------|
| 4.1 | Semantic Caching (Redis) | M | High |
| 4.2 | Input Guardrails | M | Critical |
| 4.3 | Output Guardrails (PII redaction) | S | High |
| 4.4 | Performance benchmarks + load tests | S | Medium |
| 4.5 | Continuous Evaluation loop | M | Medium |
| 4.6 | Integration tests for API + refine + evaluate | M | Medium |

**Total Phase 4:** ~L-XL effort

---

### Phase 5: Scale & Multi-Tenancy
*Enables the managed cloud offering*

| # | Item | Effort | Priority |
|---|------|--------|----------|
| 5.1 | Multi-tenancy (tenant column + scoping) | L | High (for SaaS) |
| 5.2 | RBAC (role-based authorization) | M | High (for SaaS) |
| 5.3 | Quota management per tenant | M | Medium |
| 5.4 | HA / replication setup | L | Medium |
| 5.5 | Data lifecycle management (TTL, GDPR) | S | Medium |
| 5.6 | Webhook support for async ops | S | Low |

**Total Phase 5:** ~XL effort

---

### Phase 6: Advanced RAG Patterns
*Cutting-edge capabilities*

| # | Item | Effort | Priority |
|---|------|--------|----------|
| 6.1 | Sub-Question Decomposition | M | Medium |
| 6.2 | Step-Back Prompting | S | Medium |
| 6.3 | Corrective RAG (fallback sources) | M | Low |
| 6.4 | Graph RAG (entity relationship graph) | XL | Low |
| 6.5 | Agentic iterative retrieval patterns | M | Low |

**Total Phase 6:** ~XL effort

---

## 5. Effort Legend

| Size | Meaning | Approximate Scope |
|------|---------|-------------------|
| **XS** | Trivial | Config change, a few lines |
| **S** | Small | Single file, <200 LOC |
| **M** | Medium | Multiple files, new module component, 200-800 LOC |
| **L** | Large | New module or major feature, 800-2000 LOC |
| **XL** | Extra Large | Cross-cutting concern, multiple modules affected, 2000+ LOC |

---

## 6. Key Technical References

### Protocols
- [MCP Specification (2025-11-25)](https://modelcontextprotocol.io/specification/2025-11-25)
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
- [FastMCP Library](https://pypi.org/project/fastmcp/)
- [A2A Specification](https://a2a-protocol.org/latest/specification/)
- [A2A Key Concepts](https://a2a-protocol.org/latest/topics/key-concepts/)
- [MCP + A2A Complementary](https://a2a-protocol.org/latest/topics/a2a-and-mcp/)
- [NVIDIA RAG MCP Server](https://docs.nvidia.com/rag/2.4.0/mcp.html)

### RAG Patterns
- RAG-Fusion: multi-query + reciprocal rank fusion
- HyDE: Hypothetical Document Embeddings
- CRAG: Corrective Retrieval Augmented Generation
- Self-RAG: Self-reflective retrieval
- Adaptive RAG: Dynamic strategy selection

### Production Infrastructure
- Microsoft RAG Multi-Tenancy Reference Architecture
- OpenTelemetry GenAI Semantic Conventions
- Qdrant Distributed Mode Documentation
- FastAPI Security Best Practices

### Evaluation
- RAGAS (currently integrated)
- DeepEval, TruLens, Braintrust (alternatives)
- Continuous evaluation patterns

---

## 7. Summary Scorecard

| Category | Current Score | Target Score | Gap |
|----------|--------------|--------------|-----|
| Core RAG Intelligence | 6/10 | 9/10 | Pre-retrieve, hybrid search, compression |
| Protocol Support | 3/10 | 9/10 | MCP, A2A, streaming, versioning |
| Security | 2/10 | 9/10 | Auth, authz, rate limiting, headers |
| Infrastructure | 3/10 | 8/10 | Dockerfile, K8s, CI/CD, HA |
| Observability | 3/10 | 8/10 | Metrics, alerting, dashboards |
| Quality & Safety | 4/10 | 8/10 | Guardrails, caching, benchmarks |
| Multi-tenancy | 1/10 | 7/10 | Tenant isolation, RBAC, quotas |
| **Overall** | **3.1/10** | **8.3/10** | **30+ items across 6 phases** |

---

*This document should be reviewed quarterly and updated as gaps are closed and new requirements emerge.*
