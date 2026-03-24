"""Session lifecycle management and turn recording."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger

from opiko.session.db.pg_models import SessionModel, SessionTurnModel
from opiko.session.models import SessionCreate, SessionDetail, SessionInfo, SessionTurn
from opiko.session.repository import PgSessionRepo
from opiko.shared.exceptions import SessionError


class SessionService:
    """Orchestrates session lifecycle and turn recording."""

    def __init__(self, repo: PgSessionRepo) -> None:
        self._repo = repo

    async def create_session(
        self,
        req: SessionCreate,
        *,
        default_ttl_minutes: int = 1440,
    ) -> SessionInfo:
        ttl = req.ttl_minutes if req.ttl_minutes is not None else default_ttl_minutes
        now = datetime.now(UTC)
        expires_at = now + timedelta(minutes=ttl) if ttl > 0 else None

        model = SessionModel(
            id=uuid.uuid4(),
            collection=req.collection,
            status="active",
            turn_count=0,
            metadata_=req.metadata or None,
            created_at=now,
            updated_at=now,
            expires_at=expires_at,
        )
        await self._repo.create(model)
        return self._to_info(model)

    async def get_session(
        self,
        session_id: uuid.UUID,
        *,
        turn_limit: int = 20,
    ) -> SessionDetail:
        model = await self._repo.get_by_id(session_id)
        if model is None:
            raise SessionError(f"Session {session_id} not found")

        turns = await self._repo.get_recent_turns(session_id, limit=turn_limit)
        return SessionDetail(
            **self._to_info(model).model_dump(),
            turns=[self._to_turn(t) for t in turns],
        )

    async def close_session(self, session_id: uuid.UUID) -> SessionInfo:
        closed = await self._repo.close(session_id)
        if not closed:
            model = await self._repo.get_by_id(session_id)
            if model is None:
                raise SessionError(f"Session {session_id} not found")
            raise SessionError(
                f"Session {session_id} is not active (status={model.status})"
            )
        model = await self._repo.get_by_id(session_id)
        assert model is not None
        return self._to_info(model)

    async def record_turn(
        self,
        session_id: uuid.UUID,
        query_text: str,
        *,
        rewritten_query: str | None = None,
        search_results: list[dict[str, Any]] | None = None,
        search_log_id: uuid.UUID | None = None,
        result_chunk_ids: list[uuid.UUID] | None = None,
    ) -> SessionTurn:
        model = await self._repo.get_by_id(session_id)
        if model is None:
            raise SessionError(f"Session {session_id} not found")
        if model.status != "active":
            raise SessionError(
                f"Session {session_id} is not active (status={model.status})"
            )

        turn_index = model.turn_count
        result_summary = self._build_result_summary(search_results)

        turn = SessionTurnModel(
            id=uuid.uuid4(),
            session_id=session_id,
            turn_index=turn_index,
            query_text=query_text,
            rewritten_query=rewritten_query,
            search_log_id=search_log_id,
            result_summary=result_summary,
            result_chunk_ids=result_chunk_ids,
            created_at=datetime.now(UTC),
        )
        try:
            await self._repo.add_turn(turn)
            await self._repo.increment_turn_count(session_id)
        except Exception:
            logger.opt(exception=True).warning(
                "Failed to record turn for session {session_id}",
                session_id=session_id,
            )
            raise

        return self._to_turn(turn)

    async def get_context_turns(
        self,
        session_id: uuid.UUID,
        n_turns: int = 5,
    ) -> list[SessionTurn]:
        turns = await self._repo.get_recent_turns(session_id, limit=n_turns)
        return [self._to_turn(t) for t in turns]

    async def list_sessions(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        active_only: bool = True,
    ) -> list[SessionInfo]:
        models = await self._repo.list_sessions(
            limit=limit, offset=offset, active_only=active_only
        )
        return [self._to_info(m) for m in models]

    # -- Internal helpers --

    @staticmethod
    def _build_result_summary(
        results: list[dict[str, Any]] | None,
        max_results: int = 3,
        max_chars: int = 200,
    ) -> str | None:
        if not results:
            return None
        lines: list[str] = []
        for r in results[:max_results]:
            content = r.get("content", "")
            source = r.get("source", "unknown")
            score = r.get("score", 0.0)
            snippet = content[:max_chars].replace("\n", " ")
            if len(content) > max_chars:
                snippet += "..."
            lines.append(f"[{score:.2f}] {source}: {snippet}")
        return "\n".join(lines)

    @staticmethod
    def _to_info(model: SessionModel) -> SessionInfo:
        return SessionInfo(
            id=model.id,
            status=model.status,
            collection=model.collection,
            turn_count=model.turn_count,
            created_at=model.created_at,
            updated_at=model.updated_at,
            expires_at=model.expires_at,
            metadata=model.metadata_ or {},
        )

    @staticmethod
    def _to_turn(model: SessionTurnModel) -> SessionTurn:
        return SessionTurn(
            turn_index=model.turn_index,
            query_text=model.query_text,
            rewritten_query=model.rewritten_query,
            result_summary=model.result_summary,
            result_chunk_ids=model.result_chunk_ids,
            created_at=model.created_at,
        )
