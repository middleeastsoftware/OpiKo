"""HybridSearchEngine — combines dense vector search with PG sparse search via RRF."""

from __future__ import annotations

import asyncio
import time
import uuid

from loguru import logger

from opiko.retrieve.engine import SearchEngine
from opiko.retrieve.models import EnrichedResult, SearchQuery, SearchResponse
from opiko.retrieve.sparse import PgSparseSearcher
from opiko.shared.rrf import reciprocal_rank_fusion


class HybridSearchEngine:
    """Merge dense (Qdrant) and sparse (PG full-text) results using RRF.

    Shares the same ``search(query) -> SearchResponse`` interface as
    :class:`SearchEngine`, so callers can use either interchangeably.
    """

    def __init__(
        self,
        dense_engine: SearchEngine,
        sparse_searcher: PgSparseSearcher,
    ) -> None:
        self._dense = dense_engine
        self._sparse = sparse_searcher

    async def search(self, query: SearchQuery) -> SearchResponse:
        """Run dense and sparse searches in parallel, merge via RRF."""
        start = time.perf_counter()
        top_k = query.top_k or 10

        # Run dense and sparse in parallel
        dense_task = self._dense.search(query)
        sparse_task = self._sparse.search(
            query.text, top_k=top_k, collection=query.collection
        )
        dense_response, sparse_results = await asyncio.gather(
            dense_task, sparse_task
        )

        # Merge via RRF
        dense_ranked: list[tuple[uuid.UUID, float]] = [
            (r.chunk_id, r.score) for r in dense_response.results
        ]
        merged = reciprocal_rank_fusion([dense_ranked, sparse_results])

        # Build result map from dense results for hydration data
        result_map: dict[uuid.UUID, EnrichedResult] = {
            r.chunk_id: r for r in dense_response.results
        }

        # Reorder results by RRF score, only include chunks present in dense
        # results (sparse-only results lack hydration data — skip for now)
        reordered: list[EnrichedResult] = []
        for chunk_id, rrf_score in merged[:top_k]:
            if chunk_id in result_map:
                reordered.append(
                    result_map[chunk_id].model_copy(update={"score": rrf_score})
                )

        elapsed = (time.perf_counter() - start) * 1000

        logger.info(
            "Hybrid search: {dense}d + {sparse}s -> {merged} in {ms:.1f}ms",
            dense=len(dense_ranked),
            sparse=len(sparse_results),
            merged=len(reordered),
            ms=elapsed,
        )

        return SearchResponse(
            query_id=query.id,
            query_text=query.text,
            results=reordered,
            total_results=len(reordered),
            latency_ms=round(elapsed, 2),
            collection=query.collection or dense_response.collection,
            top_k=top_k,
            score_threshold=query.score_threshold
            if query.score_threshold is not None
            else dense_response.score_threshold,
        )
