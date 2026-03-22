"""Retrieve API endpoints."""

from __future__ import annotations

import asyncio
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from loguru import logger

from opiko.api.deps import ConnDep, RefineDep, SettingsDep, get_search_engine
from opiko.api.schemas import (
    ErrorResponse,
    SearchLogDetail,
    SearchLogSummary,
    SearchRequest,
    SearchResultItem,
    SearchResultResponse,
)
from opiko.retrieve.models import SearchFilters, SearchQuery

router = APIRouter()

EngineDep = Annotated[Any, Depends(get_search_engine)]


@router.post(
    "/search",
    response_model=SearchResultResponse,
    summary="Semantic search",
    description=(
        "Execute a vector similarity search across ingested documents.\n\n"
        "Optionally scope to a `collection`; omit for cross-collection search.\n"
        "Results are ranked by cosine similarity, then refined via filtering "
        "and reranking. Hydrated with metadata and enrichments "
        "(summaries, entities, keywords) from all stores."
    ),
    responses={422: {"model": ErrorResponse, "description": "Validation error."}},
)
async def search(
    body: SearchRequest,
    engine: EngineDep,
    refine_pipeline: RefineDep,
    request: Request,
    settings: SettingsDep,
) -> SearchResultResponse:
    """Execute a vector search query with post-retrieval refinement."""
    filters = None
    if body.filters:
        filters = SearchFilters(**body.filters.model_dump())

    query = SearchQuery(
        text=body.query,
        top_k=body.top_k,
        score_threshold=body.score_threshold,
        collection=body.collection,
        filters=filters,
    )
    try:
        response = await asyncio.wait_for(
            engine.search(query),
            timeout=settings.api_request_timeout,
        )
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Search request timed out") from exc

    # Run refine pipeline (filter + rerank) on raw search results
    if response.results:
        try:
            refine_result = await refine_pipeline.refine(
                query_text=body.query,
                chunks=response.results,
            )

            # Build refined result items using reranked order and scores
            refined_items: list[SearchResultItem] = []
            for rc in refine_result.ranked_chunks:
                refined_items.append(
                    SearchResultItem(
                        chunk_id=rc.chunk_id,
                        document_id=rc.document_id,
                        score=rc.rerank_score
                        if rc.rerank_score is not None
                        else rc.original_score,
                        content=rc.content,
                        chunk_index=rc.chunk_index,
                        section_title=rc.section_title,
                        page_number=rc.page_number,
                        source=rc.source,
                        file_type=rc.file_type,
                        summary=rc.summary,
                        entities=rc.entities,
                        keywords=rc.keywords,
                    )
                )

            return SearchResultResponse(
                query_id=response.query_id,
                query_text=response.query_text,
                results=refined_items,
                total_results=len(refined_items),
                latency_ms=response.latency_ms + refine_result.latency_ms,
                collection=response.collection,
                top_k=response.top_k,
                score_threshold=response.score_threshold,
            )
        except Exception:
            logger.opt(exception=True).warning(
                "Refine pipeline failed, returning raw results"
            )

    return SearchResultResponse(**response.model_dump())


@router.get(
    "/history",
    response_model=list[SearchLogSummary],
    summary="List search history",
    description=(
        "Retrieve a paginated list of recent search queries, most recent first."
    ),
)
async def search_history(
    conn: ConnDep,
    limit: Annotated[
        int, Query(ge=1, le=100, description="Maximum number of entries to return.")
    ] = 20,
    offset: Annotated[int, Query(ge=0, description="Number of entries to skip.")] = 0,
) -> list[SearchLogSummary]:
    """List recent search history."""
    from opiko.retrieve.repository import PgSearchLogRepo

    log_repo = PgSearchLogRepo(conn.pg_session_factory)
    logs = await log_repo.list(limit=limit, offset=offset)

    return [
        SearchLogSummary(
            query_id=str(entry.query_id),
            query_text=entry.query_text,
            strategy=entry.strategy,
            collection=entry.collection,
            results_count=entry.results_count,
            latency_ms=entry.latency_ms,
            created_at=(entry.created_at.isoformat() if entry.created_at else None),
        )
        for entry in logs
    ]


@router.get(
    "/history/{query_id}",
    response_model=SearchLogDetail,
    summary="Get search log details",
    description=(
        "Retrieve a specific search log entry with full details including "
        "result chunk IDs, scores, and applied filters."
    ),
    responses={
        404: {"model": ErrorResponse, "description": "Search log not found."},
    },
)
async def get_search_log(
    query_id: uuid.UUID,
    conn: ConnDep,
) -> SearchLogDetail:
    """Get a specific search log entry."""
    from opiko.retrieve.repository import PgSearchLogRepo

    log_repo = PgSearchLogRepo(conn.pg_session_factory)
    entry = await log_repo.get_by_query_id(query_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Search log not found")

    return SearchLogDetail(
        query_id=str(entry.query_id),
        query_text=entry.query_text,
        strategy=entry.strategy,
        collection=entry.collection,
        top_k=entry.top_k,
        score_threshold=entry.score_threshold,
        results_count=entry.results_count,
        result_chunk_ids=(
            [str(cid) for cid in entry.result_chunk_ids]
            if entry.result_chunk_ids
            else []
        ),
        result_scores=entry.result_scores or [],
        latency_ms=entry.latency_ms,
        filters_applied=entry.filters_applied,
        created_at=(entry.created_at.isoformat() if entry.created_at else None),
    )
