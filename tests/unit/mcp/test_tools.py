"""Tests for MCP tool functions."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from opiko.mcp.tools import _search_impl


class TestSearchImpl:
    @pytest.mark.asyncio
    async def test_search_returns_results(self) -> None:
        mock_engine = AsyncMock()
        mock_response = MagicMock()
        mock_response.query_id = uuid.uuid4()
        mock_response.total_results = 1
        mock_response.latency_ms = 42.0

        mock_result = MagicMock()
        mock_result.content = "test content"
        mock_result.score = 0.95
        mock_result.source = "/test.pdf"
        mock_result.chunk_index = 0
        mock_result.document_id = uuid.uuid4()
        mock_result.summary = None
        mock_result.entities = None
        mock_result.keywords = None
        mock_response.results = [mock_result]

        mock_engine.search = AsyncMock(return_value=mock_response)

        result = await _search_impl(
            query="test query",
            engine=mock_engine,
            top_k=5,
            collection=None,
            score_threshold=None,
        )

        assert result["total_results"] == 1
        assert len(result["results"]) == 1
        assert result["results"][0]["content"] == "test content"
        assert result["results"][0]["score"] == 0.95

    @pytest.mark.asyncio
    async def test_search_empty_results(self) -> None:
        mock_engine = AsyncMock()
        mock_response = MagicMock()
        mock_response.query_id = uuid.uuid4()
        mock_response.total_results = 0
        mock_response.latency_ms = 10.0
        mock_response.results = []
        mock_engine.search = AsyncMock(return_value=mock_response)

        result = await _search_impl(
            query="no match", engine=mock_engine, top_k=5
        )

        assert result["total_results"] == 0
        assert result["results"] == []

    @pytest.mark.asyncio
    async def test_search_with_collection_filter(self) -> None:
        mock_engine = AsyncMock()
        mock_response = MagicMock()
        mock_response.query_id = uuid.uuid4()
        mock_response.total_results = 0
        mock_response.latency_ms = 5.0
        mock_response.results = []
        mock_engine.search = AsyncMock(return_value=mock_response)

        result = await _search_impl(
            query="test",
            engine=mock_engine,
            top_k=3,
            collection="legal",
        )

        assert result["total_results"] == 0
        # Verify the engine was called
        mock_engine.search.assert_called_once()

    @pytest.mark.asyncio
    async def test_search_latency_rounded(self) -> None:
        mock_engine = AsyncMock()
        mock_response = MagicMock()
        mock_response.query_id = uuid.uuid4()
        mock_response.total_results = 0
        mock_response.latency_ms = 42.567
        mock_response.results = []
        mock_engine.search = AsyncMock(return_value=mock_response)

        result = await _search_impl(
            query="test", engine=mock_engine, top_k=5
        )

        assert result["latency_ms"] == 42.6

    @pytest.mark.asyncio
    async def test_search_result_enrichments(self) -> None:
        mock_engine = AsyncMock()
        mock_response = MagicMock()
        mock_response.query_id = uuid.uuid4()
        mock_response.total_results = 1
        mock_response.latency_ms = 20.0

        mock_result = MagicMock()
        mock_result.content = "enriched content"
        mock_result.score = 0.88
        mock_result.source = "/doc.md"
        mock_result.chunk_index = 2
        mock_result.document_id = uuid.uuid4()
        mock_result.summary = "A brief summary"
        mock_result.entities = ["Entity1", "Entity2"]
        mock_result.keywords = ["keyword1"]
        mock_response.results = [mock_result]

        mock_engine.search = AsyncMock(return_value=mock_response)

        result = await _search_impl(
            query="enriched query", engine=mock_engine, top_k=5
        )

        assert result["results"][0]["summary"] == "A brief summary"
        assert result["results"][0]["entities"] == ["Entity1", "Entity2"]
        assert result["results"][0]["keywords"] == ["keyword1"]
