"""Tests for HybridSearchEngine."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock

import pytest

from opiko.retrieve.hybrid import HybridSearchEngine
from opiko.retrieve.models import EnrichedResult, SearchQuery, SearchResponse


def _make_enriched_result(
    chunk_id: uuid.UUID | None = None,
    score: float = 0.9,
) -> EnrichedResult:
    return EnrichedResult(
        chunk_id=chunk_id or uuid.uuid4(),
        document_id=uuid.uuid4(),
        score=score,
        content="test content",
        chunk_index=0,
        source="/test.pdf",
        file_type="pdf",
        content_hash="a" * 64,
    )


def _make_search_response(
    results: list[EnrichedResult],
    query_id: uuid.UUID | None = None,
    collection: str = "all",
) -> SearchResponse:
    return SearchResponse(
        query_id=query_id or uuid.uuid4(),
        query_text="test query",
        results=results,
        total_results=len(results),
        latency_ms=10.0,
        collection=collection,
        top_k=10,
        score_threshold=0.3,
    )


class TestHybridSearchEngine:
    @pytest.mark.asyncio
    async def test_merges_dense_and_sparse_results(self) -> None:
        cid1 = uuid.uuid4()
        cid2 = uuid.uuid4()
        cid3 = uuid.uuid4()

        r1 = _make_enriched_result(chunk_id=cid1, score=0.9)
        r2 = _make_enriched_result(chunk_id=cid2, score=0.7)
        r3 = _make_enriched_result(chunk_id=cid3, score=0.5)

        dense_response = _make_search_response([r1, r2, r3])

        dense_engine = AsyncMock()
        dense_engine.search = AsyncMock(return_value=dense_response)

        # Sparse results overlap partially: cid2 and cid3 appear, cid1 does not
        sparse_searcher = AsyncMock()
        sparse_searcher.search = AsyncMock(
            return_value=[(cid2, 0.8), (cid3, 0.6)]
        )

        hybrid = HybridSearchEngine(dense_engine, sparse_searcher)
        query = SearchQuery(text="test query", top_k=10)
        response = await hybrid.search(query)

        assert isinstance(response, SearchResponse)
        assert response.total_results == 3

        # cid2 and cid3 appear in both lists so should have higher RRF scores
        result_ids = [r.chunk_id for r in response.results]
        assert cid2 in result_ids
        assert cid3 in result_ids
        assert cid1 in result_ids

        # cid2 appears at rank 1 in dense, rank 0 in sparse -> highest combined
        # cid3 appears at rank 2 in dense, rank 1 in sparse
        # cid1 appears at rank 0 in dense only
        # Verify RRF ordering: items in both lists should rank higher
        rrf_scores = {r.chunk_id: r.score for r in response.results}
        assert rrf_scores[cid2] > rrf_scores[cid1]  # cid2 in both > cid1 in one

    @pytest.mark.asyncio
    async def test_sparse_only_results_excluded(self) -> None:
        """Chunks only in sparse results are excluded (no hydration data)."""
        cid_dense = uuid.uuid4()
        cid_sparse_only = uuid.uuid4()

        r1 = _make_enriched_result(chunk_id=cid_dense, score=0.9)
        dense_response = _make_search_response([r1])

        dense_engine = AsyncMock()
        dense_engine.search = AsyncMock(return_value=dense_response)

        sparse_searcher = AsyncMock()
        sparse_searcher.search = AsyncMock(
            return_value=[(cid_sparse_only, 0.5), (cid_dense, 0.3)]
        )

        hybrid = HybridSearchEngine(dense_engine, sparse_searcher)
        query = SearchQuery(text="test", top_k=10)
        response = await hybrid.search(query)

        result_ids = [r.chunk_id for r in response.results]
        assert cid_dense in result_ids
        assert cid_sparse_only not in result_ids

    @pytest.mark.asyncio
    async def test_empty_sparse_results(self) -> None:
        """When sparse returns nothing, dense results pass through."""
        cid1 = uuid.uuid4()
        r1 = _make_enriched_result(chunk_id=cid1, score=0.9)
        dense_response = _make_search_response([r1])

        dense_engine = AsyncMock()
        dense_engine.search = AsyncMock(return_value=dense_response)

        sparse_searcher = AsyncMock()
        sparse_searcher.search = AsyncMock(return_value=[])

        hybrid = HybridSearchEngine(dense_engine, sparse_searcher)
        query = SearchQuery(text="test", top_k=10)
        response = await hybrid.search(query)

        assert response.total_results == 1
        assert response.results[0].chunk_id == cid1

    @pytest.mark.asyncio
    async def test_empty_dense_results(self) -> None:
        """When dense returns nothing, no results (sparse-only excluded)."""
        dense_response = _make_search_response([])

        dense_engine = AsyncMock()
        dense_engine.search = AsyncMock(return_value=dense_response)

        sparse_searcher = AsyncMock()
        sparse_searcher.search = AsyncMock(
            return_value=[(uuid.uuid4(), 0.5)]
        )

        hybrid = HybridSearchEngine(dense_engine, sparse_searcher)
        query = SearchQuery(text="test", top_k=10)
        response = await hybrid.search(query)

        assert response.total_results == 0

    @pytest.mark.asyncio
    async def test_respects_top_k(self) -> None:
        """Only top_k results are returned after RRF merge."""
        results = [
            _make_enriched_result(score=0.9 - i * 0.1) for i in range(5)
        ]
        dense_response = _make_search_response(results)

        dense_engine = AsyncMock()
        dense_engine.search = AsyncMock(return_value=dense_response)

        sparse_searcher = AsyncMock()
        sparse_searcher.search = AsyncMock(return_value=[])

        hybrid = HybridSearchEngine(dense_engine, sparse_searcher)
        query = SearchQuery(text="test", top_k=3)
        response = await hybrid.search(query)

        assert response.total_results <= 3

    @pytest.mark.asyncio
    async def test_parallel_execution(self) -> None:
        """Dense and sparse engines are called concurrently."""
        dense_response = _make_search_response([])
        dense_engine = AsyncMock()
        dense_engine.search = AsyncMock(return_value=dense_response)

        sparse_searcher = AsyncMock()
        sparse_searcher.search = AsyncMock(return_value=[])

        hybrid = HybridSearchEngine(dense_engine, sparse_searcher)
        query = SearchQuery(text="test", top_k=5, collection="docs")
        await hybrid.search(query)

        dense_engine.search.assert_awaited_once_with(query)
        sparse_searcher.search.assert_awaited_once_with(
            "test", top_k=5, collection="docs"
        )

    @pytest.mark.asyncio
    async def test_response_metadata(self) -> None:
        """Response preserves query metadata."""
        dense_response = _make_search_response([], collection="my_col")
        dense_engine = AsyncMock()
        dense_engine.search = AsyncMock(return_value=dense_response)

        sparse_searcher = AsyncMock()
        sparse_searcher.search = AsyncMock(return_value=[])

        hybrid = HybridSearchEngine(dense_engine, sparse_searcher)
        query = SearchQuery(
            text="test", top_k=5, collection="my_col", score_threshold=0.5
        )
        response = await hybrid.search(query)

        assert response.query_text == "test"
        assert response.collection == "my_col"
        assert response.top_k == 5
        assert response.score_threshold == 0.5
        assert response.latency_ms > 0

    @pytest.mark.asyncio
    async def test_rrf_scores_replace_original(self) -> None:
        """Result scores should be RRF scores, not original dense scores."""
        cid = uuid.uuid4()
        r = _make_enriched_result(chunk_id=cid, score=0.95)
        dense_response = _make_search_response([r])

        dense_engine = AsyncMock()
        dense_engine.search = AsyncMock(return_value=dense_response)

        sparse_searcher = AsyncMock()
        sparse_searcher.search = AsyncMock(return_value=[(cid, 0.7)])

        hybrid = HybridSearchEngine(dense_engine, sparse_searcher)
        query = SearchQuery(text="test", top_k=10)
        response = await hybrid.search(query)

        # RRF score is 1/(60+0+1) + 1/(60+0+1) = 2/61 ~ 0.0328
        # It should NOT be the original 0.95
        assert response.results[0].score != 0.95
        assert response.results[0].score > 0  # RRF score is positive
