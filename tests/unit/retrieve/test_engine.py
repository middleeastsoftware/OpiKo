"""Tests for SearchEngine."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, PropertyMock

import pytest

from opiko.retrieve.engine import SearchEngine
from opiko.retrieve.models import (
    EnrichedResult,
    SearchFilters,
    SearchQuery,
    SearchResponse,
)
from opiko.shared.config import OpiKoSettings, qdrant_collection_name
from opiko.shared.exceptions import RetrieveError


def _make_settings() -> OpiKoSettings:
    return OpiKoSettings(
        pg_password="test",
        retrieve_top_k=5,
        retrieve_score_threshold=0.3,
    )


def _make_embedder(model: str = "test-model") -> MagicMock:
    embedder = MagicMock()
    type(embedder).model_name = PropertyMock(return_value=model)
    type(embedder).dimensions = PropertyMock(return_value=3)
    embedder.embed = AsyncMock(return_value=[[0.1, 0.2, 0.3]])
    return embedder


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


def _make_engine(
    embedder: MagicMock | None = None,
    vector_store: AsyncMock | None = None,
    filter_builder: AsyncMock | None = None,
    hydrator: AsyncMock | None = None,
    search_logger: AsyncMock | None = None,
    settings: OpiKoSettings | None = None,
) -> SearchEngine:
    return SearchEngine(
        embedder=embedder or _make_embedder(),
        vector_store=vector_store or AsyncMock(),
        filter_builder=filter_builder
        or AsyncMock(
            build=AsyncMock(return_value=None),
        ),
        hydrator=hydrator
        or AsyncMock(
            hydrate=AsyncMock(return_value=[]),
        ),
        search_logger=search_logger
        or AsyncMock(
            log=AsyncMock(),
        ),
        settings=settings or _make_settings(),
    )


class TestCollectionName:
    def test_simple(self) -> None:
        assert qdrant_collection_name("my-model") == "opiko_my-model"

    def test_slashes(self) -> None:
        assert qdrant_collection_name("org/model") == "opiko_org_model"


class TestSearchEngine:
    @pytest.mark.asyncio
    async def test_full_search_flow(self) -> None:
        cid = uuid.uuid4()
        enriched = _make_enriched_result(chunk_id=cid)

        embedder = _make_embedder()
        vector_store = AsyncMock()
        vector_store.search = AsyncMock(
            return_value=[
                {"chunk_id": str(cid), "score": 0.9, "payload": {}},
            ],
        )
        hydrator = AsyncMock()
        hydrator.hydrate = AsyncMock(return_value=[enriched])
        search_logger = AsyncMock(log=AsyncMock())

        engine = _make_engine(
            embedder=embedder,
            vector_store=vector_store,
            hydrator=hydrator,
            search_logger=search_logger,
        )

        query = SearchQuery(text="what is RAG?")
        response = await engine.search(query)

        assert isinstance(response, SearchResponse)
        assert response.total_results == 1
        assert response.results[0].chunk_id == cid
        assert response.latency_ms > 0
        embedder.embed.assert_awaited_once_with(["what is RAG?"])
        search_logger.log.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_empty_results(self) -> None:
        vector_store = AsyncMock()
        vector_store.search = AsyncMock(return_value=[])
        hydrator = AsyncMock()
        hydrator.hydrate = AsyncMock(return_value=[])

        engine = _make_engine(
            vector_store=vector_store,
            hydrator=hydrator,
        )
        response = await engine.search(SearchQuery(text="nothing"))
        assert response.total_results == 0
        assert response.results == []

    @pytest.mark.asyncio
    async def test_filter_short_circuit(self) -> None:
        filter_builder = AsyncMock()
        filter_builder.build = AsyncMock(
            return_value={"document_ids": []},
        )
        vector_store = AsyncMock()

        engine = _make_engine(
            filter_builder=filter_builder,
            vector_store=vector_store,
        )
        query = SearchQuery(
            text="test",
            filters=SearchFilters(source="/nonexistent"),
        )
        response = await engine.search(query)

        assert response.total_results == 0
        vector_store.search.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_uses_query_overrides(self) -> None:
        vector_store = AsyncMock()
        vector_store.search = AsyncMock(return_value=[])
        hydrator = AsyncMock()
        hydrator.hydrate = AsyncMock(return_value=[])

        engine = _make_engine(
            vector_store=vector_store,
            hydrator=hydrator,
        )
        query = SearchQuery(
            text="test",
            top_k=10,
            score_threshold=0.5,
            collection="legal_docs",
        )
        response = await engine.search(query)

        assert response.top_k == 10
        assert response.score_threshold == 0.5
        assert response.collection == "legal_docs"
        vector_store.search.assert_awaited_once()
        call_kwargs = vector_store.search.call_args.kwargs
        assert call_kwargs["top_k"] == 10
        assert call_kwargs["score_threshold"] == 0.5
        # Physical Qdrant collection is always model-derived
        assert call_kwargs["collection_name"] == "opiko_test-model"
        # Logical collection is passed as a filter
        assert call_kwargs["filters"]["collection"] == "legal_docs"

    @pytest.mark.asyncio
    async def test_defaults_from_settings(self) -> None:
        vector_store = AsyncMock()
        vector_store.search = AsyncMock(return_value=[])
        hydrator = AsyncMock()
        hydrator.hydrate = AsyncMock(return_value=[])

        settings = _make_settings()
        engine = _make_engine(
            vector_store=vector_store,
            hydrator=hydrator,
            settings=settings,
        )
        response = await engine.search(SearchQuery(text="test"))

        assert response.top_k == 5
        assert response.score_threshold == 0.3
        # No collection specified → searches all, physical Qdrant collection used
        assert response.collection == "all"
        call_kwargs = vector_store.search.call_args.kwargs
        assert call_kwargs["collection_name"] == "opiko_test-model"

    @pytest.mark.asyncio
    async def test_embed_failure_raises_retrieve_error(self) -> None:
        embedder = _make_embedder()
        embedder.embed = AsyncMock(
            side_effect=RuntimeError("API down"),
        )
        engine = _make_engine(embedder=embedder)

        with pytest.raises(RetrieveError, match="Query embedding failed"):
            await engine.search(SearchQuery(text="test"))

    @pytest.mark.asyncio
    async def test_logger_failure_does_not_propagate(self) -> None:
        vector_store = AsyncMock()
        vector_store.search = AsyncMock(return_value=[])
        hydrator = AsyncMock()
        hydrator.hydrate = AsyncMock(return_value=[])
        search_logger = AsyncMock()
        search_logger.log = AsyncMock(
            side_effect=RuntimeError("DB write failed"),
        )

        engine = _make_engine(
            vector_store=vector_store,
            hydrator=hydrator,
            search_logger=search_logger,
        )

        # The SearchLogger.log() swallows exceptions internally,
        # but if it propagated, SearchEngine wraps in RetrieveError.
        # This test verifies the engine doesn't crash.
        response = await engine.search(SearchQuery(text="test"))
        assert response.total_results == 0
