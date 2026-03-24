"""Retrieve API endpoints."""

from __future__ import annotations

import asyncio
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from loguru import logger

from opiko.api.deps import (
    ConnDep,
    PreRetrieveDep,
    RefineDep,
    ResolverDep,
    RouterDep,
    SettingsDep,
    SettingsResolverDep,
    get_search_engine_or_hybrid,
)
from opiko.api.schemas import (
    ErrorResponse,
    RouteDecisionSchema,
    SearchLogDetail,
    SearchLogSummary,
    SearchRequest,
    SearchResultItem,
    SearchResultResponse,
)
from opiko.retrieve.models import SearchFilters, SearchQuery, SearchResponse

router = APIRouter()

EngineDep = Annotated[Any, Depends(get_search_engine_or_hybrid)]


async def _record_session_turn(
    body: SearchRequest,
    resp: SearchResultResponse,
    conn: ConnDep,
) -> None:
    """Record a session turn after search, if session_id is set."""
    if not body.session_id:
        return
    try:
        from opiko.session.repository import PgSessionRepo
        from opiko.session.service import SessionService

        svc = SessionService(PgSessionRepo(conn.pg_session_factory))
        results_for_summary = [
            {"content": r.content, "source": r.source, "score": r.score}
            for r in resp.results
        ]
        chunk_ids = [r.chunk_id for r in resp.results] or None
        await svc.record_turn(
            body.session_id,
            body.query,
            rewritten_query=resp.rewritten_query,
            search_results=results_for_summary,
            search_log_id=resp.query_id,
            result_chunk_ids=chunk_ids,
        )
    except Exception:
        logger.opt(exception=True).warning(
            "Failed to record session turn for {session_id}",
            session_id=body.session_id,
        )


def _build_result_items(response: SearchResponse) -> list[SearchResultItem]:
    """Build API result items from a raw SearchResponse."""
    return [
        SearchResultItem(
            chunk_id=r.chunk_id,
            document_id=r.document_id,
            score=r.score,
            content=r.content,
            chunk_index=r.chunk_index,
            section_title=r.section_title,
            page_number=r.page_number,
            source=r.source,
            file_type=r.file_type,
            summary=r.summary,
            entities=r.entities,
            keywords=r.keywords,
        )
        for r in response.results
    ]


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
    pre_retrieve: PreRetrieveDep,
    query_router: RouterDep,
    request: Request,
    settings: SettingsDep,
    conn: ConnDep,
    sr: SettingsResolverDep,
    resolver: ResolverDep,
) -> SearchResultResponse:
    """Execute a vector search query with post-retrieval refinement."""
    effective = sr if sr is not None else settings
    filters = None
    if body.filters:
        filters = SearchFilters(**body.filters.model_dump())

    # --- Session-aware contextual rewriting ---
    session_rewritten_query: str | None = None
    if body.session_id and effective.session_enabled:
        try:
            from opiko.generate import get_llm_client
            from opiko.pre_retrieve.contextual_rewriter import ContextualRewriter
            from opiko.session.repository import PgSessionRepo
            from opiko.session.service import SessionService

            session_svc = SessionService(PgSessionRepo(conn.pg_session_factory))
            context_turns = await session_svc.get_context_turns(
                body.session_id,
                n_turns=effective.session_context_turns,
            )
            if context_turns:
                model = effective.session_context_model or effective.pre_retrieve_model
                client = await get_llm_client(model, settings, resolver=resolver)
                rewriter = ContextualRewriter(client, context_turns)
                transform_results = await rewriter.transform(body.query)
                first = transform_results[0] if transform_results else None
                if first and first.strategy == "contextual_rewrite":
                    session_rewritten_query = first.transformed_text
        except Exception:
            logger.opt(exception=True).warning(
                "Session context rewriting failed, using original query"
            )

    # --- Query routing ---
    route_decision_schema: RouteDecisionSchema | None = None
    routed_collection: str | None = None

    if query_router is not None:
        try:
            decision = await query_router.route(body.query)
            route_decision_schema = RouteDecisionSchema(
                strategy=decision.strategy,
                confidence=decision.confidence,
                collection=decision.collection,
                reasoning=decision.reasoning,
            )
            if decision.collection:
                routed_collection = decision.collection
        except Exception:
            logger.opt(exception=True).warning(
                "Query routing failed, proceeding with defaults"
            )

    # --- Pre-retrieval query transformation ---
    search_text = session_rewritten_query or body.query
    original_query: str | None = (
        session_rewritten_query if session_rewritten_query else None
    )
    pre_retrieve_latency = 0.0

    if pre_retrieve is not None:
        try:
            transform_result = await pre_retrieve.run(body.query)
            pre_retrieve_latency = transform_result.latency_ms

            if transform_result.queries:
                # Multi-query: run parallel searches and merge via RRF
                if len(transform_result.queries) > 1:
                    effective_collection = body.collection or routed_collection
                    search_tasks = [
                        asyncio.wait_for(
                            engine.search(
                                SearchQuery(
                                    text=tq.transformed_text,
                                    top_k=body.top_k,
                                    score_threshold=body.score_threshold,
                                    collection=effective_collection,
                                    filters=filters,
                                )
                            ),
                            timeout=settings.api_request_timeout,
                        )
                        for tq in transform_result.queries
                    ]
                    responses = await asyncio.gather(*search_tasks)

                    from opiko.shared.rrf import reciprocal_rank_fusion

                    ranked_lists = [
                        [(r.chunk_id, r.score) for r in resp.results]
                        for resp in responses
                    ]
                    merged_scores = dict(reciprocal_rank_fusion(ranked_lists))

                    # Collect all unique results keyed by chunk_id
                    results_by_id: dict[uuid.UUID, Any] = {}
                    for resp in responses:
                        for r in resp.results:
                            if r.chunk_id not in results_by_id:
                                results_by_id[r.chunk_id] = r

                    # Sort by RRF score and build items
                    sorted_ids = sorted(
                        merged_scores.keys(),
                        key=lambda cid: merged_scores[cid],
                        reverse=True,
                    )
                    # Respect top_k
                    effective_top_k = body.top_k or settings.retrieve_top_k
                    sorted_ids = sorted_ids[:effective_top_k]

                    merged_items: list[SearchResultItem] = []
                    for cid in sorted_ids:
                        r = results_by_id[cid]
                        merged_items.append(
                            SearchResultItem(
                                chunk_id=r.chunk_id,
                                document_id=r.document_id,
                                score=merged_scores[cid],
                                content=r.content,
                                chunk_index=r.chunk_index,
                                section_title=r.section_title,
                                page_number=r.page_number,
                                source=r.source,
                                file_type=r.file_type,
                                summary=r.summary,
                                entities=r.entities,
                                keywords=r.keywords,
                            )
                        )

                    first_resp = responses[0]
                    total_latency = (
                        max(resp.latency_ms for resp in responses)
                        + pre_retrieve_latency
                    )
                    rrf_resp = SearchResultResponse(
                        query_id=first_resp.query_id,
                        query_text=body.query,
                        original_query=body.query,
                        route_decision=route_decision_schema,
                        results=merged_items,
                        total_results=len(merged_items),
                        latency_ms=total_latency,
                        collection=first_resp.collection,
                        top_k=effective_top_k,
                        score_threshold=first_resp.score_threshold,
                        session_id=body.session_id,
                        rewritten_query=session_rewritten_query,
                    )
                    await _record_session_turn(body, rrf_resp, conn)
                    return rrf_resp

                # Single rewritten query
                original_query = body.query
                search_text = transform_result.queries[0].transformed_text
        except Exception:
            logger.opt(exception=True).warning(
                "Pre-retrieve pipeline failed, using original query"
            )

    query = SearchQuery(
        text=search_text,
        top_k=body.top_k,
        score_threshold=body.score_threshold,
        collection=body.collection or routed_collection,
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

            resp = SearchResultResponse(
                query_id=response.query_id,
                query_text=response.query_text,
                original_query=original_query,
                route_decision=route_decision_schema,
                results=refined_items,
                total_results=len(refined_items),
                latency_ms=(
                    response.latency_ms
                    + refine_result.latency_ms
                    + pre_retrieve_latency
                ),
                collection=response.collection,
                top_k=response.top_k,
                score_threshold=response.score_threshold,
                session_id=body.session_id,
                rewritten_query=session_rewritten_query,
            )
            await _record_session_turn(body, resp, conn)
            return resp
        except Exception:
            logger.opt(exception=True).warning(
                "Refine pipeline failed, returning raw results"
            )

    resp = SearchResultResponse(
        **response.model_dump(),
        original_query=original_query,
        route_decision=route_decision_schema,
        session_id=body.session_id,
        rewritten_query=session_rewritten_query,
    )
    await _record_session_turn(body, resp, conn)
    return resp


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
