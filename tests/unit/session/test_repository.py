"""Tests for PgSessionRepo."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from opiko.session.db.pg_models import SessionModel, SessionTurnModel
from opiko.session.repository import PgSessionRepo


def _make_session(
    status: str = "active",
    expires_at: datetime | None = None,
) -> SessionModel:
    return SessionModel(
        id=uuid.uuid4(),
        collection="test",
        status=status,
        turn_count=0,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        expires_at=expires_at,
    )


def _make_turn(
    session_id: uuid.UUID | None = None,
    turn_index: int = 0,
) -> SessionTurnModel:
    return SessionTurnModel(
        id=uuid.uuid4(),
        session_id=session_id or uuid.uuid4(),
        turn_index=turn_index,
        query_text="test query",
        created_at=datetime.now(UTC),
    )


def _mock_session_scope(repo, session):
    """Patch _session_scope to yield a mock db session."""
    ctx = patch.object(repo, "_session_scope")
    mock_scope = ctx.__enter__()
    mock_scope.return_value.__aenter__ = AsyncMock(
        return_value=session,
    )
    mock_scope.return_value.__aexit__ = AsyncMock(
        return_value=False,
    )
    return ctx


class TestPgSessionRepo:
    @pytest.mark.asyncio
    async def test_create_adds_and_flushes(self) -> None:
        session = AsyncMock()
        session.add = MagicMock()
        repo = PgSessionRepo(MagicMock())
        model = _make_session()

        with patch.object(repo, "_session_scope") as mock_scope:
            mock_scope.return_value.__aenter__ = AsyncMock(
                return_value=session,
            )
            mock_scope.return_value.__aexit__ = AsyncMock(
                return_value=False,
            )
            await repo.create(model)

        session.add.assert_called_once_with(model)
        session.flush.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_get_by_id_returns_session(self) -> None:
        model = _make_session()
        session = AsyncMock()
        session.scalar = AsyncMock(return_value=model)
        repo = PgSessionRepo(MagicMock())

        with patch.object(repo, "_session_scope") as mock_scope:
            mock_scope.return_value.__aenter__ = AsyncMock(
                return_value=session,
            )
            mock_scope.return_value.__aexit__ = AsyncMock(
                return_value=False,
            )
            result = await repo.get_by_id(model.id)

        assert result is model

    @pytest.mark.asyncio
    async def test_get_by_id_returns_none(self) -> None:
        session = AsyncMock()
        session.scalar = AsyncMock(return_value=None)
        repo = PgSessionRepo(MagicMock())

        with patch.object(repo, "_session_scope") as mock_scope:
            mock_scope.return_value.__aenter__ = AsyncMock(
                return_value=session,
            )
            mock_scope.return_value.__aexit__ = AsyncMock(
                return_value=False,
            )
            result = await repo.get_by_id(uuid.uuid4())

        assert result is None

    @pytest.mark.asyncio
    async def test_get_by_id_lazy_expires(self) -> None:
        past = datetime.now(UTC) - timedelta(hours=1)
        model = _make_session(expires_at=past)
        assert model.status == "active"

        session = AsyncMock()
        session.scalar = AsyncMock(return_value=model)
        repo = PgSessionRepo(MagicMock())

        with patch.object(repo, "_session_scope") as mock_scope:
            mock_scope.return_value.__aenter__ = AsyncMock(
                return_value=session,
            )
            mock_scope.return_value.__aexit__ = AsyncMock(
                return_value=False,
            )
            result = await repo.get_by_id(model.id)

        assert result is not None
        assert result.status == "expired"
        session.flush.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_close_returns_true(self) -> None:
        session = AsyncMock()
        exec_result = MagicMock()
        exec_result.rowcount = 1
        session.execute = AsyncMock(return_value=exec_result)
        repo = PgSessionRepo(MagicMock())

        with patch.object(repo, "_session_scope") as mock_scope:
            mock_scope.return_value.__aenter__ = AsyncMock(
                return_value=session,
            )
            mock_scope.return_value.__aexit__ = AsyncMock(
                return_value=False,
            )
            result = await repo.close(uuid.uuid4())

        assert result is True

    @pytest.mark.asyncio
    async def test_close_returns_false_when_not_active(self) -> None:
        session = AsyncMock()
        exec_result = MagicMock()
        exec_result.rowcount = 0
        session.execute = AsyncMock(return_value=exec_result)
        repo = PgSessionRepo(MagicMock())

        with patch.object(repo, "_session_scope") as mock_scope:
            mock_scope.return_value.__aenter__ = AsyncMock(
                return_value=session,
            )
            mock_scope.return_value.__aexit__ = AsyncMock(
                return_value=False,
            )
            result = await repo.close(uuid.uuid4())

        assert result is False

    @pytest.mark.asyncio
    async def test_add_turn_adds_and_flushes(self) -> None:
        session = AsyncMock()
        session.add = MagicMock()
        repo = PgSessionRepo(MagicMock())
        turn = _make_turn()

        with patch.object(repo, "_session_scope") as mock_scope:
            mock_scope.return_value.__aenter__ = AsyncMock(
                return_value=session,
            )
            mock_scope.return_value.__aexit__ = AsyncMock(
                return_value=False,
            )
            await repo.add_turn(turn)

        session.add.assert_called_once_with(turn)
        session.flush.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_get_recent_turns_returns_chronological(
        self,
    ) -> None:
        sid = uuid.uuid4()
        t0 = _make_turn(sid, 0)
        t1 = _make_turn(sid, 1)
        t2 = _make_turn(sid, 2)

        session = AsyncMock()
        scalars_result = MagicMock()
        # DB returns desc order
        scalars_result.__iter__ = MagicMock(
            return_value=iter([t2, t1, t0]),
        )
        session.scalars = AsyncMock(return_value=scalars_result)
        repo = PgSessionRepo(MagicMock())

        with patch.object(repo, "_session_scope") as mock_scope:
            mock_scope.return_value.__aenter__ = AsyncMock(
                return_value=session,
            )
            mock_scope.return_value.__aexit__ = AsyncMock(
                return_value=False,
            )
            result = await repo.get_recent_turns(sid, limit=3)

        # Should be reversed to chronological
        assert result == [t0, t1, t2]

    @pytest.mark.asyncio
    async def test_increment_turn_count(self) -> None:
        session = AsyncMock()
        session.execute = AsyncMock()
        repo = PgSessionRepo(MagicMock())

        with patch.object(repo, "_session_scope") as mock_scope:
            mock_scope.return_value.__aenter__ = AsyncMock(
                return_value=session,
            )
            mock_scope.return_value.__aexit__ = AsyncMock(
                return_value=False,
            )
            await repo.increment_turn_count(uuid.uuid4())

        session.execute.assert_awaited_once()
