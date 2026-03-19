"""Tests for PgSearchLogRepo."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from opiko.retrieve.db.pg_models import SearchLogModel
from opiko.retrieve.repository import PgSearchLogRepo


def _make_log(
    query_text: str = "test query",
    results_count: int = 3,
) -> SearchLogModel:
    return SearchLogModel(
        id=uuid.uuid4(),
        query_id=uuid.uuid4(),
        query_text=query_text,
        strategy="dense",
        collection="opiko_test",
        top_k=5,
        score_threshold=0.3,
        results_count=results_count,
        latency_ms=42.5,
        created_at=datetime.now(UTC),
    )


class TestPgSearchLogRepo:
    @pytest.mark.asyncio
    async def test_create_adds_and_flushes(self) -> None:
        session = AsyncMock()
        session.add = MagicMock()
        factory = MagicMock()

        repo = PgSearchLogRepo(factory)
        log = _make_log()

        with patch.object(repo, "_session_scope") as mock_scope:
            mock_scope.return_value.__aenter__ = AsyncMock(
                return_value=session,
            )
            mock_scope.return_value.__aexit__ = AsyncMock(
                return_value=False,
            )
            await repo.create(log)

        session.add.assert_called_once_with(log)
        session.flush.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_list_returns_ordered_results(self) -> None:
        log1 = _make_log("query 1")
        log2 = _make_log("query 2")

        session = AsyncMock()
        scalars_result = MagicMock()
        scalars_result.__iter__ = MagicMock(
            return_value=iter([log1, log2]),
        )
        session.scalars = AsyncMock(return_value=scalars_result)
        factory = MagicMock()

        repo = PgSearchLogRepo(factory)

        with patch.object(repo, "_session_scope") as mock_scope:
            mock_scope.return_value.__aenter__ = AsyncMock(
                return_value=session,
            )
            mock_scope.return_value.__aexit__ = AsyncMock(
                return_value=False,
            )
            results = await repo.list(limit=10, offset=0)

        assert len(results) == 2
        session.scalars.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_count_returns_integer(self) -> None:
        session = AsyncMock()
        session.scalar = AsyncMock(return_value=42)
        factory = MagicMock()

        repo = PgSearchLogRepo(factory)

        with patch.object(repo, "_session_scope") as mock_scope:
            mock_scope.return_value.__aenter__ = AsyncMock(
                return_value=session,
            )
            mock_scope.return_value.__aexit__ = AsyncMock(
                return_value=False,
            )
            result = await repo.count()

        assert result == 42

    @pytest.mark.asyncio
    async def test_count_returns_zero_for_none(self) -> None:
        session = AsyncMock()
        session.scalar = AsyncMock(return_value=None)
        factory = MagicMock()

        repo = PgSearchLogRepo(factory)

        with patch.object(repo, "_session_scope") as mock_scope:
            mock_scope.return_value.__aenter__ = AsyncMock(
                return_value=session,
            )
            mock_scope.return_value.__aexit__ = AsyncMock(
                return_value=False,
            )
            result = await repo.count()

        assert result == 0

    @pytest.mark.asyncio
    async def test_get_by_query_id_returns_none_for_missing(self) -> None:
        session = AsyncMock()
        session.scalar = AsyncMock(return_value=None)
        factory = MagicMock()

        repo = PgSearchLogRepo(factory)

        with patch.object(repo, "_session_scope") as mock_scope:
            mock_scope.return_value.__aenter__ = AsyncMock(
                return_value=session,
            )
            mock_scope.return_value.__aexit__ = AsyncMock(
                return_value=False,
            )
            result = await repo.get_by_query_id(uuid.uuid4())

        assert result is None

    @pytest.mark.asyncio
    async def test_get_by_query_id_returns_log(self) -> None:
        log = _make_log()
        session = AsyncMock()
        session.scalar = AsyncMock(return_value=log)
        factory = MagicMock()

        repo = PgSearchLogRepo(factory)

        with patch.object(repo, "_session_scope") as mock_scope:
            mock_scope.return_value.__aenter__ = AsyncMock(
                return_value=session,
            )
            mock_scope.return_value.__aexit__ = AsyncMock(
                return_value=False,
            )
            result = await repo.get_by_query_id(log.query_id)

        assert result is log
