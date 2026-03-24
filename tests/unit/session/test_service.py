"""Tests for SessionService."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from opiko.session.db.pg_models import SessionModel, SessionTurnModel
from opiko.session.models import SessionCreate
from opiko.session.service import SessionService
from opiko.shared.exceptions import SessionError


def _make_session_model(
    status: str = "active",
    turn_count: int = 0,
) -> SessionModel:
    model = MagicMock(spec=SessionModel)
    model.id = uuid.uuid4()
    model.collection = "test"
    model.status = status
    model.turn_count = turn_count
    model.metadata_ = {"key": "val"}
    model.created_at = datetime.now(UTC)
    model.updated_at = datetime.now(UTC)
    model.expires_at = None
    model.closed_at = None
    return model


def _make_turn_model(turn_index: int = 0) -> SessionTurnModel:
    model = MagicMock(spec=SessionTurnModel)
    model.turn_index = turn_index
    model.query_text = f"query {turn_index}"
    model.rewritten_query = None
    model.result_summary = None
    model.result_chunk_ids = None
    model.created_at = datetime.now(UTC)
    return model


class TestCreateSession:
    @pytest.mark.asyncio
    async def test_computes_expires_at(self) -> None:
        repo = AsyncMock()
        repo.create = AsyncMock()
        svc = SessionService(repo)

        req = SessionCreate(collection="docs", ttl_minutes=60)
        info = await svc.create_session(req, default_ttl_minutes=1440)

        assert info.collection == "docs"
        assert info.status == "active"
        assert info.expires_at is not None
        repo.create.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_uses_default_ttl(self) -> None:
        repo = AsyncMock()
        repo.create = AsyncMock()
        svc = SessionService(repo)

        req = SessionCreate()
        info = await svc.create_session(req, default_ttl_minutes=30)

        assert info.expires_at is not None
        repo.create.assert_awaited_once()


class TestGetSession:
    @pytest.mark.asyncio
    async def test_returns_detail_with_turns(self) -> None:
        model = _make_session_model()
        turns = [_make_turn_model(0), _make_turn_model(1)]

        repo = AsyncMock()
        repo.get_by_id = AsyncMock(return_value=model)
        repo.get_recent_turns = AsyncMock(return_value=turns)
        svc = SessionService(repo)

        detail = await svc.get_session(model.id)

        assert detail.turn_count == model.turn_count
        assert len(detail.turns) == 2
        assert detail.turns[0].turn_index == 0

    @pytest.mark.asyncio
    async def test_raises_on_not_found(self) -> None:
        repo = AsyncMock()
        repo.get_by_id = AsyncMock(return_value=None)
        svc = SessionService(repo)

        with pytest.raises(SessionError, match="not found"):
            await svc.get_session(uuid.uuid4())


class TestCloseSession:
    @pytest.mark.asyncio
    async def test_success(self) -> None:
        model = _make_session_model(status="closed")
        repo = AsyncMock()
        repo.close = AsyncMock(return_value=True)
        repo.get_by_id = AsyncMock(return_value=model)
        svc = SessionService(repo)

        info = await svc.close_session(model.id)
        assert info.status == "closed"

    @pytest.mark.asyncio
    async def test_raises_on_not_active(self) -> None:
        model = _make_session_model(status="closed")
        repo = AsyncMock()
        repo.close = AsyncMock(return_value=False)
        repo.get_by_id = AsyncMock(return_value=model)
        svc = SessionService(repo)

        with pytest.raises(SessionError, match="not active"):
            await svc.close_session(model.id)

    @pytest.mark.asyncio
    async def test_raises_on_not_found(self) -> None:
        repo = AsyncMock()
        repo.close = AsyncMock(return_value=False)
        repo.get_by_id = AsyncMock(return_value=None)
        svc = SessionService(repo)

        with pytest.raises(SessionError, match="not found"):
            await svc.close_session(uuid.uuid4())


class TestRecordTurn:
    @pytest.mark.asyncio
    async def test_stores_and_increments(self) -> None:
        model = _make_session_model(turn_count=2)
        repo = AsyncMock()
        repo.get_by_id = AsyncMock(return_value=model)
        repo.add_turn = AsyncMock()
        repo.increment_turn_count = AsyncMock()
        svc = SessionService(repo)

        turn = await svc.record_turn(
            model.id,
            "test query",
            search_results=[
                {"content": "result text", "source": "a.pdf", "score": 0.9}
            ],
        )

        assert turn.query_text == "test query"
        assert turn.turn_index == 2  # matches turn_count
        repo.add_turn.assert_awaited_once()
        repo.increment_turn_count.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_raises_on_inactive(self) -> None:
        model = _make_session_model(status="closed")
        repo = AsyncMock()
        repo.get_by_id = AsyncMock(return_value=model)
        svc = SessionService(repo)

        with pytest.raises(SessionError, match="not active"):
            await svc.record_turn(model.id, "query")


class TestBuildResultSummary:
    def test_truncates_content(self) -> None:
        results = [
            {
                "content": "a" * 300,
                "source": "doc.pdf",
                "score": 0.9,
            }
        ]
        summary = SessionService._build_result_summary(results)
        assert summary is not None
        assert "..." in summary
        assert "doc.pdf" in summary

    def test_returns_none_on_empty(self) -> None:
        assert SessionService._build_result_summary(None) is None
        assert SessionService._build_result_summary([]) is None


class TestGetContextTurns:
    @pytest.mark.asyncio
    async def test_delegates_to_repo(self) -> None:
        turns = [_make_turn_model(0)]
        repo = AsyncMock()
        repo.get_recent_turns = AsyncMock(return_value=turns)
        svc = SessionService(repo)

        result = await svc.get_context_turns(uuid.uuid4(), n_turns=3)
        assert len(result) == 1
        repo.get_recent_turns.assert_awaited_once()


class TestListSessions:
    @pytest.mark.asyncio
    async def test_delegates_to_repo(self) -> None:
        models = [_make_session_model()]
        repo = AsyncMock()
        repo.list_sessions = AsyncMock(return_value=models)
        svc = SessionService(repo)

        result = await svc.list_sessions(limit=10, active_only=True)
        assert len(result) == 1
        repo.list_sessions.assert_awaited_once()
