"""Tests for PgSparseSearcher."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from opiko.retrieve.sparse import PgSparseSearcher


def _make_session_factory(rows: list[tuple[uuid.UUID, float]]) -> AsyncMock:
    """Build a mock async_sessionmaker that returns *rows* from execute."""
    # Each row needs .id and .rank attributes
    mock_rows = []
    for chunk_id, rank in rows:
        row = MagicMock()
        row.id = chunk_id
        row.rank = rank
        mock_rows.append(row)

    result = MagicMock()
    result.all.return_value = mock_rows

    session = AsyncMock()
    session.execute = AsyncMock(return_value=result)
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)

    factory = MagicMock()
    factory.return_value = session
    return factory


class TestPgSparseSearcher:
    @pytest.mark.asyncio
    async def test_search_returns_ranked_results(self) -> None:
        cid1 = uuid.uuid4()
        cid2 = uuid.uuid4()
        factory = _make_session_factory([(cid1, 0.85), (cid2, 0.42)])

        searcher = PgSparseSearcher(factory)
        results = await searcher.search("machine learning", top_k=5)

        assert len(results) == 2
        assert results[0] == (cid1, 0.85)
        assert results[1] == (cid2, 0.42)

        # Verify SQL was executed with correct params
        session = factory.return_value
        session.execute.assert_awaited_once()
        call_args = session.execute.call_args
        params = call_args[0][1]
        assert params["query"] == "machine learning"
        assert params["top_k"] == 5
        # When no collection is given the searcher omits the unused bind param
        # (its SQL branch has no :collection placeholder).
        assert params.get("collection") is None

    @pytest.mark.asyncio
    async def test_search_with_collection_filter(self) -> None:
        factory = _make_session_factory([])

        searcher = PgSparseSearcher(factory)
        results = await searcher.search(
            "test query", top_k=10, collection="legal_docs"
        )

        assert results == []

        session = factory.return_value
        params = session.execute.call_args[0][1]
        assert params["collection"] == "legal_docs"

    @pytest.mark.asyncio
    async def test_search_empty_results(self) -> None:
        factory = _make_session_factory([])

        searcher = PgSparseSearcher(factory)
        results = await searcher.search("no matches here")

        assert results == []

    @pytest.mark.asyncio
    async def test_search_respects_top_k(self) -> None:
        factory = _make_session_factory([])

        searcher = PgSparseSearcher(factory)
        await searcher.search("query", top_k=3)

        session = factory.return_value
        params = session.execute.call_args[0][1]
        assert params["top_k"] == 3

    @pytest.mark.asyncio
    async def test_rank_values_are_floats(self) -> None:
        cid = uuid.uuid4()
        factory = _make_session_factory([(cid, 1)])  # int rank value

        searcher = PgSparseSearcher(factory)
        results = await searcher.search("test")

        assert isinstance(results[0][1], float)
