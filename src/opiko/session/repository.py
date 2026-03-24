"""PostgreSQL repository for sessions and session turns."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import func

from opiko.ingest.repositories.pg_base import PgRepoBase
from opiko.session.db.pg_models import SessionModel, SessionTurnModel


class PgSessionRepo(PgRepoBase):
    """CRUD operations for sessions in PostgreSQL."""

    # -- Session CRUD --

    async def create(
        self,
        session: SessionModel,
        *,
        db_session: AsyncSession | None = None,
    ) -> None:
        async with self._session_scope(db_session) as s:
            s.add(session)
            await s.flush()

    async def get_by_id(
        self,
        session_id: uuid.UUID,
        *,
        db_session: AsyncSession | None = None,
    ) -> SessionModel | None:
        async with self._session_scope(db_session) as s:
            stmt = select(SessionModel).where(SessionModel.id == session_id)
            result = await s.scalar(stmt)
            if result is None:
                return None
            # Lazy expiry check
            if (
                result.status == "active"
                and result.expires_at is not None
                and result.expires_at <= datetime.now(result.expires_at.tzinfo)
            ):
                result.status = "expired"
                await s.flush()
            return result

    async def list_sessions(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        active_only: bool = True,
        db_session: AsyncSession | None = None,
    ) -> list[SessionModel]:
        async with self._session_scope(db_session) as s:
            stmt = select(SessionModel)
            if active_only:
                stmt = stmt.where(SessionModel.status == "active")
            stmt = (
                stmt.order_by(SessionModel.updated_at.desc())
                .limit(limit)
                .offset(offset)
            )
            results = await s.scalars(stmt)
            return list(results)

    async def close(
        self,
        session_id: uuid.UUID,
        *,
        db_session: AsyncSession | None = None,
    ) -> bool:
        async with self._session_scope(db_session) as s:
            stmt = (
                update(SessionModel)
                .where(
                    SessionModel.id == session_id,
                    SessionModel.status == "active",
                )
                .values(status="closed", closed_at=func.now())
            )
            result = await s.execute(stmt)
            return result.rowcount > 0  # type: ignore[union-attr]

    # -- Turn CRUD --

    async def add_turn(
        self,
        turn: SessionTurnModel,
        *,
        db_session: AsyncSession | None = None,
    ) -> None:
        async with self._session_scope(db_session) as s:
            s.add(turn)
            await s.flush()

    async def get_recent_turns(
        self,
        session_id: uuid.UUID,
        *,
        limit: int = 5,
        db_session: AsyncSession | None = None,
    ) -> list[SessionTurnModel]:
        async with self._session_scope(db_session) as s:
            stmt = (
                select(SessionTurnModel)
                .where(SessionTurnModel.session_id == session_id)
                .order_by(SessionTurnModel.turn_index.desc())
                .limit(limit)
            )
            results = await s.scalars(stmt)
            turns = list(results)
            turns.reverse()  # Return in chronological order
            return turns

    async def increment_turn_count(
        self,
        session_id: uuid.UUID,
        *,
        db_session: AsyncSession | None = None,
    ) -> None:
        async with self._session_scope(db_session) as s:
            stmt = (
                update(SessionModel)
                .where(SessionModel.id == session_id)
                .values(turn_count=SessionModel.turn_count + 1)
            )
            await s.execute(stmt)

    async def expire_stale(
        self,
        now: datetime,
        *,
        db_session: AsyncSession | None = None,
    ) -> int:
        async with self._session_scope(db_session) as s:
            stmt = (
                update(SessionModel)
                .where(
                    SessionModel.status == "active",
                    SessionModel.expires_at <= now,
                )
                .values(status="expired")
            )
            result = await s.execute(stmt)
            return result.rowcount  # type: ignore[union-attr]
