"""Tests for MCP session-related tool functions."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from opiko.mcp.tools import _search_impl


class TestSearchImplSession:
    @pytest.mark.asyncio
    async def test_includes_session_id_when_provided(self) -> None:
        mock_engine = AsyncMock()
        mock_response = MagicMock()
        mock_response.query_id = uuid.uuid4()
        mock_response.total_results = 0
        mock_response.latency_ms = 10.0
        mock_response.results = []
        mock_engine.search = AsyncMock(return_value=mock_response)

        sid = str(uuid.uuid4())
        result = await _search_impl(
            query="test",
            engine=mock_engine,
            session_id=sid,
            rewritten_query="rewritten test",
        )

        assert result["session_id"] == sid
        assert result["rewritten_query"] == "rewritten test"

    @pytest.mark.asyncio
    async def test_omits_session_id_when_none(self) -> None:
        mock_engine = AsyncMock()
        mock_response = MagicMock()
        mock_response.query_id = uuid.uuid4()
        mock_response.total_results = 0
        mock_response.latency_ms = 10.0
        mock_response.results = []
        mock_engine.search = AsyncMock(return_value=mock_response)

        result = await _search_impl(
            query="test",
            engine=mock_engine,
        )

        assert "session_id" not in result
        assert "rewritten_query" not in result
