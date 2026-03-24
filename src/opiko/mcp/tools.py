"""MCP tools exposing all OpiKo capabilities."""

from __future__ import annotations

import uuid
from typing import Any

from fastmcp import Context

from opiko.mcp.server import mcp

# ---------------------------------------------------------------------------
# Helpers — extract lifespan context and build services
# ---------------------------------------------------------------------------


def _ctx_parts(ctx: Context) -> tuple:
    """Extract lifespan context parts.

    Returns (conn, settings, settings_resolver, resolver).
    """
    lc = ctx.request_context.lifespan_context
    conn = lc["conn"]
    settings = lc["settings"]
    settings_resolver = lc["settings_resolver"]
    resolver = lc["resolver"]
    return conn, settings, settings_resolver, resolver


async def _build_search_engine(
    conn: Any,
    settings: Any,
    settings_resolver: Any,
    resolver: Any,
) -> Any:
    """Build a SearchEngine from connection manager (mirrors deps.py)."""
    from opiko.ingest.repositories.mongo_enrichment import MongoEnrichmentRepo
    from opiko.ingest.repositories.mongo_metadata import MongoMetadataRepo
    from opiko.ingest.repositories.pg_chunk import PgChunkRepo
    from opiko.ingest.repositories.pg_document import PgDocumentRepo
    from opiko.ingest.repositories.vector_store import QdrantVectorStore
    from opiko.retrieve.embeddings import get_query_embedder
    from opiko.retrieve.engine import SearchEngine
    from opiko.retrieve.filters import FilterBuilder
    from opiko.retrieve.hydrator import ResultHydrator
    from opiko.retrieve.logger import SearchLogger
    from opiko.retrieve.repository import PgSearchLogRepo

    doc_repo = PgDocumentRepo(conn.pg_session_factory)
    chunk_repo = PgChunkRepo(conn.pg_session_factory)
    metadata_repo = MongoMetadataRepo(conn.mongo_db)
    enrichment_repo = MongoEnrichmentRepo(conn.mongo_db)
    vector_store = QdrantVectorStore(conn.qdrant_client)
    log_repo = PgSearchLogRepo(conn.pg_session_factory)

    embedder = await get_query_embedder(settings, resolver=resolver)
    effective_settings = (
        settings_resolver if settings_resolver is not None else settings
    )
    filter_builder = FilterBuilder(doc_repo, metadata_repo)
    hydrator = ResultHydrator(chunk_repo, enrichment_repo, settings=effective_settings)
    search_logger = SearchLogger(log_repo)

    return SearchEngine(
        embedder=embedder,
        vector_store=vector_store,
        filter_builder=filter_builder,
        hydrator=hydrator,
        search_logger=search_logger,
        settings=effective_settings,
    )


# ---------------------------------------------------------------------------
# Standalone impl functions (testable without MCP context)
# ---------------------------------------------------------------------------


async def _search_impl(
    query: str,
    engine: Any,
    top_k: int = 5,
    collection: str | None = None,
    score_threshold: float | None = None,
    session_id: str | None = None,
    rewritten_query: str | None = None,
) -> dict[str, Any]:
    """Execute a search query and return serialized results."""
    from opiko.retrieve.models import SearchQuery

    sid = uuid.UUID(session_id) if session_id else None
    q = SearchQuery(
        text=query,
        top_k=top_k,
        collection=collection,
        score_threshold=score_threshold,
        session_id=sid,
    )
    response = await engine.search(q)
    result: dict[str, Any] = {
        "query_id": str(response.query_id),
        "total_results": response.total_results,
        "latency_ms": round(response.latency_ms, 1),
        "results": [
            {
                "content": r.content,
                "score": r.score,
                "source": r.source,
                "chunk_index": r.chunk_index,
                "document_id": str(r.document_id),
                "summary": r.summary,
                "entities": r.entities,
                "keywords": r.keywords,
            }
            for r in response.results
        ],
    }
    if session_id:
        result["session_id"] = session_id
    if rewritten_query:
        result["rewritten_query"] = rewritten_query
    return result


# ---------------------------------------------------------------------------
# MCP Tools — Retrieve
# ---------------------------------------------------------------------------


@mcp.tool
async def search(
    query: str,
    ctx: Context,
    top_k: int = 5,
    collection: str | None = None,
    score_threshold: float | None = None,
    session_id: str | None = None,
) -> dict[str, Any]:
    """Search documents using natural language.

    Returns ranked results with content, relevance scores, source info,
    and any available enrichments (summaries, entities, keywords).

    Pass a session_id (from session_create) to enable context-aware search
    that uses conversation history for query understanding.
    """
    conn, settings, sr, resolver = _ctx_parts(ctx)
    engine = await _build_search_engine(conn, settings, sr, resolver)
    effective = sr if sr is not None else settings

    rewritten_query: str | None = None
    search_text = query

    # Session-aware contextual rewriting
    if session_id and effective.session_enabled:
        try:
            from opiko.generate import get_llm_client
            from opiko.pre_retrieve.contextual_rewriter import ContextualRewriter

            svc = _build_session_service(conn)
            context_turns = await svc.get_context_turns(
                uuid.UUID(session_id),
                n_turns=effective.session_context_turns,
            )

            if context_turns:
                model = effective.session_context_model or effective.pre_retrieve_model
                client = await get_llm_client(model, settings, resolver=resolver)
                rewriter = ContextualRewriter(client, context_turns)
                transform_results = await rewriter.transform(query)
                first = transform_results[0] if transform_results else None
                if first and first.strategy == "contextual_rewrite":
                    rewritten_query = first.transformed_text
                    search_text = rewritten_query
        except Exception:
            from loguru import logger

            logger.opt(exception=True).warning(
                "Session context rewriting failed, using original query"
            )

    result = await _search_impl(
        search_text, engine, top_k, collection, score_threshold,
        session_id=session_id, rewritten_query=rewritten_query,
    )

    # Record turn in session
    if session_id and effective.session_enabled:
        try:
            svc = _build_session_service(conn)
            chunk_ids = [
                uuid.UUID(r["document_id"]) for r in result.get("results", [])
            ]
            await svc.record_turn(
                uuid.UUID(session_id),
                query,
                rewritten_query=rewritten_query,
                search_results=result.get("results"),
                search_log_id=(
                    uuid.UUID(result["query_id"]) if "query_id" in result else None
                ),
                result_chunk_ids=chunk_ids or None,
            )
        except Exception:
            from loguru import logger

            logger.opt(exception=True).warning(
                "Failed to record session turn for {session_id}",
                session_id=session_id,
            )

    return result


@mcp.tool
async def search_history(
    ctx: Context,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """List recent search queries with their results and latency."""
    conn, *_ = _ctx_parts(ctx)
    from opiko.retrieve.repository import PgSearchLogRepo

    repo = PgSearchLogRepo(conn.pg_session_factory)
    logs = await repo.list(limit=limit)
    return [
        {
            "query_id": str(log.query_id),
            "query_text": log.query_text,
            "results_count": log.results_count,
            "latency_ms": log.latency_ms,
            "created_at": str(log.created_at),
        }
        for log in logs
    ]


# ---------------------------------------------------------------------------
# MCP Tools — Ingest
# ---------------------------------------------------------------------------


@mcp.tool
async def ingest(
    source: str,
    ctx: Context,
    collection: str = "default",
) -> dict[str, Any]:
    """Ingest documents from a file path, directory, or URL.

    Documents are loaded, chunked, and stored in PostgreSQL + MongoDB.
    After ingestion, run the 'embed' tool to generate vector embeddings.
    """
    conn, settings, _sr, _resolver = _ctx_parts(ctx)
    from opiko.ingest.factories import build_ingest_pipeline

    pipeline = await build_ingest_pipeline(conn, settings)
    report = await pipeline.run(source, profile=None, collection=collection)
    return {
        "job_id": str(report.job.id),
        "status": report.job.status,
        "total_docs": report.job.total_docs,
        "succeeded": report.job.succeeded,
        "failed": report.job.failed,
        "skipped": report.job.skipped,
        "duration_seconds": report.job.duration_seconds,
        "errors": [
            {"error_type": e.error_type, "message": e.message, "step": e.step}
            for e in report.errors
        ],
    }


@mcp.tool
async def ingest_status(
    job_id: str,
    ctx: Context,
) -> dict[str, Any]:
    """Check the status of an ingest job by its ID."""
    conn, *_ = _ctx_parts(ctx)
    from opiko.ingest.repositories.pg_job import PgJobRepo

    repo = PgJobRepo(conn.pg_session_factory)
    job = await repo.get_by_id(uuid.UUID(job_id))
    if job is None:
        return {"error": f"Job {job_id} not found"}
    return {
        "job_id": str(job.id),
        "status": job.status,
        "total_docs": job.total_docs,
        "succeeded": job.succeeded,
        "failed": job.failed,
        "skipped": job.skipped,
        "duration_seconds": job.duration_seconds,
    }


@mcp.tool
async def embed(ctx: Context) -> dict[str, Any]:
    """Run pending embedding jobs.

    Generates vector embeddings for recently ingested document chunks
    that haven't been embedded yet. Required after ingestion for
    search to work on new documents.
    """
    conn, settings, sr, resolver = _ctx_parts(ctx)
    from opiko.ingest.embeddings.factory import get_embedder
    from opiko.ingest.jobs.embed_job import EmbedJob
    from opiko.ingest.repositories.pg_chunk import PgChunkRepo
    from opiko.ingest.repositories.pg_document import PgDocumentRepo
    from opiko.ingest.repositories.vector_store import QdrantVectorStore

    chunk_repo = PgChunkRepo(conn.pg_session_factory)
    doc_repo = PgDocumentRepo(conn.pg_session_factory)
    vector_store = QdrantVectorStore(conn.qdrant_client)
    embedder = await get_embedder(settings, resolver=resolver)

    effective_settings = sr if sr is not None else settings
    job = EmbedJob(
        embedder=embedder,
        chunk_repo=chunk_repo,
        vector_store=vector_store,
        settings=effective_settings,
        doc_repo=doc_repo,
    )
    count = await job.run()
    return {"chunks_embedded": count}


@mcp.tool
async def enrich(
    ctx: Context,
    force: bool = False,
) -> dict[str, Any]:
    """Run enrichment on chunks (summaries, entities, keywords).

    Enrichments enhance search quality by adding metadata to chunks.
    Use force=True to re-enrich already processed chunks.
    """
    conn, settings, sr, resolver = _ctx_parts(ctx)
    from opiko.ingest.enrichment.scheduler import get_enrichers
    from opiko.ingest.jobs.enrich_job import EnrichJob
    from opiko.ingest.repositories.mongo_enrichment import MongoEnrichmentRepo
    from opiko.ingest.repositories.pg_chunk import PgChunkRepo

    chunk_repo = PgChunkRepo(conn.pg_session_factory)
    enrichment_repo = MongoEnrichmentRepo(conn.mongo_db)
    enrichers = await get_enrichers(settings, resolver=resolver)

    effective_settings = sr if sr is not None else settings
    job = EnrichJob(
        enrichers=enrichers,
        chunk_repo=chunk_repo,
        enrichment_repo=enrichment_repo,
        settings=effective_settings,
    )
    count = await job.run(force=force)
    return {"chunks_enriched": count}


# ---------------------------------------------------------------------------
# MCP Tools — Documents & Collections
# ---------------------------------------------------------------------------


@mcp.tool
async def list_documents(
    ctx: Context,
    collection: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    """List ingested documents with status and metadata.

    Optionally filter by collection. Returns document ID, source,
    file type, status, chunk count, and timestamps.
    """
    conn, *_ = _ctx_parts(ctx)
    from opiko.ingest.repositories.pg_document import PgDocumentRepo

    repo = PgDocumentRepo(conn.pg_session_factory)
    docs = await repo.list(collection=collection, limit=limit, offset=offset)
    return {
        "count": len(docs),
        "documents": [
            {
                "id": str(d.id),
                "source": d.source,
                "file_type": d.file_type,
                "status": d.status,
                "total_chunks": d.total_chunks,
                "collection": d.collection,
                "created_at": str(d.created_at),
            }
            for d in docs
        ],
    }


@mcp.tool
async def get_document(
    document_id: str,
    ctx: Context,
) -> dict[str, Any]:
    """Get document details including all its chunks."""
    conn, *_ = _ctx_parts(ctx)
    from opiko.ingest.repositories.pg_chunk import PgChunkRepo
    from opiko.ingest.repositories.pg_document import PgDocumentRepo

    doc_repo = PgDocumentRepo(conn.pg_session_factory)
    chunk_repo = PgChunkRepo(conn.pg_session_factory)

    doc = await doc_repo.get_by_id(uuid.UUID(document_id))
    if doc is None:
        return {"error": f"Document {document_id} not found"}
    chunks = await chunk_repo.get_by_document(doc.id)
    return {
        "id": str(doc.id),
        "source": doc.source,
        "file_type": doc.file_type,
        "status": doc.status,
        "total_chunks": doc.total_chunks,
        "collection": doc.collection,
        "chunks": [
            {
                "id": str(c.id),
                "content": c.content[:500],
                "chunk_index": c.chunk_index,
                "embedding_status": c.embedding_status,
            }
            for c in chunks
        ],
    }


@mcp.tool
async def list_collections(ctx: Context) -> list[dict[str, Any]]:
    """List all document collections with document counts."""
    conn, *_ = _ctx_parts(ctx)
    from sqlalchemy import func, select

    from opiko.ingest.db.pg_models import DocumentModel

    async with conn.pg_session_factory() as session:
        result = await session.execute(
            select(
                DocumentModel.collection,
                func.count(DocumentModel.id).label("doc_count"),
            ).group_by(DocumentModel.collection)
        )
        return [
            {"collection": row.collection, "document_count": row.doc_count}
            for row in result.all()
        ]


# ---------------------------------------------------------------------------
# MCP Tools — Evaluate
# ---------------------------------------------------------------------------


@mcp.tool
async def evaluate(
    query: str,
    answer: str,
    context_chunks: list[dict[str, Any]],
    ctx: Context,
    ground_truth: str | None = None,
) -> dict[str, Any]:
    """Evaluate a question-answer pair for quality.

    Runs RAGAS metrics (faithfulness, relevancy, precision, recall)
    and citation accuracy. Returns scores and feedback.

    context_chunks should be a list of dicts with keys:
    chunk_id (UUID string), content, source, and optionally page_number.
    """
    conn, settings, sr, resolver = _ctx_parts(ctx)
    from opiko.evaluate.engine import EvalEngine
    from opiko.evaluate.feedback import FeedbackAnalyzer
    from opiko.evaluate.judge import JudgeLLM
    from opiko.evaluate.logger import EvalLogger
    from opiko.evaluate.metrics.citation import CitationAccuracyMetric
    from opiko.evaluate.metrics.ragas_adapter import RagasAdapter
    from opiko.evaluate.models import EvalChunk, EvalRequest
    from opiko.evaluate.repository import PgEvalLogRepo
    from opiko.generate.llm.factory import get_llm_client

    effective_settings = sr if sr is not None else settings

    client = await get_llm_client(
        model=effective_settings.evaluate_judge_model,
        settings=settings,
        temperature=0.0,
        max_tokens=1024,
        resolver=resolver,
    )
    judge = JudgeLLM(client)
    ragas = RagasAdapter(judge)
    citation = CitationAccuracyMetric(judge)
    feedback = FeedbackAnalyzer(effective_settings)
    repo = PgEvalLogRepo(conn.pg_session_factory)
    eval_logger = EvalLogger(repo)

    engine = EvalEngine(
        ragas=ragas,
        citation_metric=citation,
        feedback_analyzer=feedback,
        logger=eval_logger,
        settings=effective_settings,
    )

    chunks = [EvalChunk(**c) for c in context_chunks]
    req = EvalRequest(
        query_text=query,
        answer=answer,
        context_chunks=chunks,
        ground_truth=ground_truth,
    )
    result = await engine.evaluate(req)
    return {
        "overall_score": result.overall_score,
        "faithfulness": result.faithfulness,
        "answer_relevancy": result.answer_relevancy,
        "context_precision": result.context_precision,
        "context_recall": result.context_recall,
        "hallucination": result.hallucination,
        "citation_accuracy": result.citation_accuracy,
        "feedback_target": result.feedback_target,
        "feedback_reason": result.feedback_reason,
    }


# ---------------------------------------------------------------------------
# MCP Tools — System
# ---------------------------------------------------------------------------


@mcp.tool
async def health(ctx: Context) -> dict[str, Any]:
    """Check health of all storage backends.

    Returns status for PostgreSQL, MongoDB, Qdrant, and
    optional object store (S3/Garage).
    """
    conn, *_ = _ctx_parts(ctx)
    from opiko.health import HealthChecker

    checker = HealthChecker(conn)
    report = await checker.check_all()
    return {
        "overall_healthy": report.overall_healthy,
        "stores": [
            {
                "name": s.name,
                "healthy": s.healthy,
                "latency_ms": round(s.latency_ms, 1),
                "error": s.error,
            }
            for s in report.stores
        ],
    }


@mcp.tool
async def store_credential(
    provider: str,
    name: str,
    value: str,
    ctx: Context,
) -> dict[str, Any]:
    """Store an encrypted API key for a provider.

    Provider examples: 'openai', 'cohere', 'anthropic'.
    The key is encrypted at rest using Fernet.
    """
    lc = ctx.request_context.lifespan_context
    cred_repo = lc["cred_repo"]
    if cred_repo is None:
        return {"error": "Credential storage requires OPIKO_CREDENTIAL_ENCRYPTION_KEY"}
    await cred_repo.store(provider=provider, name=name, raw_value=value)
    return {
        "provider": provider,
        "name": name,
        "stored": True,
    }


@mcp.tool
async def get_settings(ctx: Context) -> dict[str, Any]:
    """View current OpiKo settings with sources (default/env/db).

    Secret values (API keys, passwords) are masked.
    """
    from opiko.shared.config import OpiKoSettings as _OpiKoSettings

    _, settings, sr, _ = _ctx_parts(ctx)
    effective = sr if sr is not None else settings
    secret_patterns = {"password", "api_key", "secret", "encryption_key"}
    result = {}
    for field_name in _OpiKoSettings.model_fields:
        val = getattr(effective, field_name, None)
        if any(p in field_name for p in secret_patterns):
            val = "********" if val else None
        result[field_name] = val
    return result


@mcp.tool
async def update_setting(
    key: str,
    value: Any,
    ctx: Context,
) -> dict[str, Any]:
    """Update a runtime setting.

    Only settings registered as overridable can be changed.
    Changes take effect immediately without server restart.
    """
    conn, _, sr, _ = _ctx_parts(ctx)

    if sr is None:
        return {"error": "Settings resolver not available (DB not configured)"}

    from opiko.shared.repositories.pg_settings import PgSettingsOverrideRepo
    from opiko.shared.settings_registry import (
        OVERRIDABLE_SETTINGS,
        SETTINGS_CATEGORIES,
        validate_setting_value,
    )

    if key not in OVERRIDABLE_SETTINGS:
        return {"error": f"Setting '{key}' is not overridable"}

    try:
        validated = validate_setting_value(key, value)
    except (ValueError, KeyError) as exc:
        return {"error": str(exc)}

    category = SETTINGS_CATEGORIES[key]
    old_value = getattr(sr, key, None)

    repo = PgSettingsOverrideRepo(conn.pg_session_factory)
    await repo.upsert(key, validated, category=category.value, updated_by="mcp")
    await sr.load_overrides()

    return {"key": key, "old_value": old_value, "new_value": validated}


# ---------------------------------------------------------------------------
# Helpers — Session
# ---------------------------------------------------------------------------


def _build_session_service(conn: Any) -> Any:
    """Build a SessionService from connection manager."""
    from opiko.session.repository import PgSessionRepo
    from opiko.session.service import SessionService

    repo = PgSessionRepo(conn.pg_session_factory)
    return SessionService(repo)


# ---------------------------------------------------------------------------
# MCP Tools — Sessions
# ---------------------------------------------------------------------------


@mcp.tool
async def session_create(
    ctx: Context,
    collection: str | None = None,
    metadata: dict[str, Any] | None = None,
    ttl_minutes: int | None = None,
) -> dict[str, Any]:
    """Create a new conversation session for context-aware search.

    Sessions track query history across multiple searches. Pass the
    returned session_id to the search tool for context-aware retrieval
    that resolves coreferences and maintains topic continuity.
    """
    conn, settings, sr, _ = _ctx_parts(ctx)
    from opiko.session.models import SessionCreate

    effective = sr if sr is not None else settings

    svc = _build_session_service(conn)
    req = SessionCreate(
        collection=collection,
        metadata=metadata or {},
        ttl_minutes=ttl_minutes,
    )
    info = await svc.create_session(
        req, default_ttl_minutes=effective.session_ttl_minutes
    )
    return {
        "session_id": str(info.id),
        "status": info.status,
        "collection": info.collection,
        "expires_at": str(info.expires_at) if info.expires_at else None,
    }


@mcp.tool
async def session_close(
    session_id: str,
    ctx: Context,
) -> dict[str, Any]:
    """Close an active session.

    Closed sessions cannot accept new searches but their history
    remains accessible.
    """
    conn, *_ = _ctx_parts(ctx)
    svc = _build_session_service(conn)
    try:
        info = await svc.close_session(uuid.UUID(session_id))
        return {"session_id": str(info.id), "status": info.status}
    except Exception as exc:
        return {"error": str(exc)}


@mcp.tool
async def session_get(
    session_id: str,
    ctx: Context,
) -> dict[str, Any]:
    """Get session details and recent conversation turns.

    Returns session metadata and the most recent turns including
    queries, rewritten queries, and result summaries.
    """
    conn, *_ = _ctx_parts(ctx)
    svc = _build_session_service(conn)
    try:
        detail = await svc.get_session(uuid.UUID(session_id))
        return {
            "session_id": str(detail.id),
            "status": detail.status,
            "collection": detail.collection,
            "turn_count": detail.turn_count,
            "created_at": str(detail.created_at),
            "expires_at": str(detail.expires_at) if detail.expires_at else None,
            "metadata": detail.metadata,
            "turns": [
                {
                    "turn_index": t.turn_index,
                    "query_text": t.query_text,
                    "rewritten_query": t.rewritten_query,
                    "result_summary": t.result_summary,
                    "created_at": str(t.created_at),
                }
                for t in detail.turns
            ],
        }
    except Exception as exc:
        return {"error": str(exc)}


@mcp.tool
async def session_list(
    ctx: Context,
    limit: int = 20,
    active_only: bool = True,
) -> list[dict[str, Any]]:
    """List conversation sessions.

    Returns a summary of each session including ID, status,
    collection, turn count, and timestamps.
    """
    conn, *_ = _ctx_parts(ctx)
    svc = _build_session_service(conn)
    sessions = await svc.list_sessions(limit=limit, active_only=active_only)
    return [
        {
            "session_id": str(s.id),
            "status": s.status,
            "collection": s.collection,
            "turn_count": s.turn_count,
            "created_at": str(s.created_at),
            "expires_at": str(s.expires_at) if s.expires_at else None,
        }
        for s in sessions
    ]
