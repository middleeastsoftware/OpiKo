"""POST /retrieve/chat — vector search + graph enrichment + LLM generation."""

from __future__ import annotations

import time
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel, Field

from opiko.api.deps import (
    ConnDep,
    RefineDep,
    ResolverDep,
    SettingsDep,
    SettingsResolverDep,
    get_graph_enricher,
    get_search_engine_or_hybrid,
)
from opiko.api.schemas import SearchResultItem
from opiko.graph.models import GraphMode
from opiko.graph.prompt import build_llm_messages
from opiko.retrieve.models import SearchFilters, SearchQuery

router = APIRouter()

EngineDep = Annotated[Any, Depends(get_search_engine_or_hybrid)]

# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------


class ChatRequest(BaseModel):
    """Request body for chat-style RAG with LLM generation."""

    query: str = Field(min_length=1, description="User's question.")
    collection: str | None = Field(None, description="Collection to search.")
    top_k: int | None = Field(None, ge=1, le=50, description="Max chunks to retrieve.")
    score_threshold: float | None = Field(
        None, ge=0.0, le=1.0, description="Minimum similarity score."
    )
    graph_mode: str | None = Field(None, description="Override enrichment mode.")
    conversation_history: list[dict] = Field(
        default_factory=list, description="Previous conversation turns."
    )
    filters: dict | None = Field(None, description="Search filters.")


class ChatResponse(BaseModel):
    """Response from the chat endpoint."""

    query_id: uuid.UUID = Field(description="Unique ID for this request.")
    answer: str = Field(description="LLM-generated answer.")
    chunks_used: list[SearchResultItem] = Field(
        description="Refined chunks with graph context when available."
    )
    query_graph_context: str | None = Field(
        None, description="Query-level graph context."
    )
    entities_found: int = Field(0, description="Total graph entities matched.")
    relations_found: int = Field(0, description="Total graph relations retrieved.")
    latency_ms: float = Field(description="End-to-end latency in milliseconds.")


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------


@router.post(
    "/chat",
    response_model=ChatResponse,
    summary="Chat with RAG",
    description=(
        "Combines vector search, graph enrichment, and LLM generation "
        "into a single call. Returns a generated answer alongside the "
        "source chunks and graph context used."
    ),
)
async def chat(
    body: ChatRequest,
    engine: EngineDep,
    refine_pipeline: RefineDep,
    conn: ConnDep,
    settings: SettingsDep,
    settings_resolver: SettingsResolverDep,
    resolver: ResolverDep,
) -> ChatResponse:
    """Execute a RAG chat: search, refine, graph enrich, LLM generate."""
    t0 = time.perf_counter()
    query_id = uuid.uuid4()

    # Build graph enricher with collection from the already-parsed body
    graph_enricher = await get_graph_enricher(
        conn, settings_resolver, collection=body.collection,
    )

    # ------------------------------------------------------------------
    # Step 1 — Vector search
    # ------------------------------------------------------------------
    filters = SearchFilters(**body.filters) if body.filters else None
    query = SearchQuery(
        text=body.query,
        top_k=body.top_k,
        score_threshold=body.score_threshold,
        collection=body.collection,
        filters=filters,
    )
    try:
        response = await engine.search(query)
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"Vector search unavailable: {exc}"
        ) from exc

    if not response.results:
        raise HTTPException(
            status_code=404, detail="No results found for the given query."
        )

    # ------------------------------------------------------------------
    # Step 2 — Refine (filter + rerank)
    # ------------------------------------------------------------------
    refine_result = None
    try:
        refine_result = await refine_pipeline.refine(
            query_text=body.query,
            chunks=response.results,
        )
    except Exception:
        logger.opt(exception=True).warning(
            "Refine pipeline failed — using raw search results"
        )

    # Use refined chunks when available, otherwise raw results
    if refine_result is not None:
        refined_chunks = list(refine_result.ranked_chunks)
    else:
        refined_chunks = list(response.results)

    # ------------------------------------------------------------------
    # Step 3 — Graph enrichment
    # ------------------------------------------------------------------
    graph_output = None
    if graph_enricher is not None and refined_chunks:
        try:
            mode = GraphMode(body.graph_mode) if body.graph_mode else None
            graph_output = await graph_enricher.enrich(
                query=body.query,
                results=refined_chunks,
                mode=mode,
            )
        except Exception:
            logger.opt(exception=True).warning(
                "GraphEnricher failed — continuing without graph context"
            )

    # ------------------------------------------------------------------
    # Step 4 — Build result items
    # ------------------------------------------------------------------
    chunk_items: list[SearchResultItem] = []
    for rc in refined_chunks:
        # Determine score: RankedChunk has rerank_score, EnrichedResult does not
        rerank = getattr(rc, "rerank_score", None)
        original = getattr(rc, "original_score", None)
        score = rerank if rerank is not None else (original if original is not None else rc.score)

        chunk_graph_ctx = None
        if graph_output and graph_output.chunk_graph_contexts:
            chunk_graph_ctx = graph_output.chunk_graph_contexts.get(str(rc.chunk_id))

        chunk_items.append(
            SearchResultItem(
                chunk_id=rc.chunk_id,
                document_id=rc.document_id,
                score=score,
                content=rc.content,
                chunk_index=rc.chunk_index,
                section_title=rc.section_title,
                page_number=rc.page_number,
                source=rc.source,
                file_type=rc.file_type,
                summary=getattr(rc, "summary", None),
                entities=getattr(rc, "entities", None),
                keywords=getattr(rc, "keywords", None),
                graph_context=chunk_graph_ctx,
            )
        )

    # ------------------------------------------------------------------
    # Step 5 — Build LLM messages
    # ------------------------------------------------------------------
    messages = build_llm_messages(
        query=body.query,
        chunks=chunk_items,
        query_graph_context=graph_output.query_graph_context if graph_output else None,
        conversation_history=body.conversation_history or None,
    )

    # ------------------------------------------------------------------
    # Step 6 — LLM generation
    # ------------------------------------------------------------------
    try:
        from opiko.generate.llm.factory import get_llm_client

        llm_client = await get_llm_client(
            model=settings_resolver.graph_chat_model,
            settings=settings,
            temperature=0.5,
            max_tokens=2048,
            resolver=resolver,
        )
        answer = await llm_client.complete_messages(messages)
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"LLM generation failed: {exc}"
        ) from exc

    # ------------------------------------------------------------------
    # Step 7 — Return response
    # ------------------------------------------------------------------
    latency_ms = (time.perf_counter() - t0) * 1000
    return ChatResponse(
        query_id=query_id,
        answer=answer,
        chunks_used=chunk_items,
        query_graph_context=graph_output.query_graph_context if graph_output else None,
        entities_found=graph_output.entities_found if graph_output else 0,
        relations_found=graph_output.relations_found if graph_output else 0,
        latency_ms=latency_ms,
    )
