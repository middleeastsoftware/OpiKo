"""PostgreSQL repository for search logs."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from opiko.ingest.repositories.pg_base import PgRepoBase
from opiko.retrieve.db.pg_models import SearchLogModel


class PgSearchLogRepo(PgRepoBase):
    """CRUD operations for search logs in PostgreSQL."""

    async def create(
        self,
        log: SearchLogModel,
        *,
        session: AsyncSession | None = None,
    ) -> None:
        async with self._session_scope(session) as s:
            s.add(log)
            await s.flush()

    async def list(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        session: AsyncSession | None = None,
    ) -> list[SearchLogModel]:
        async with self._session_scope(session) as s:
            stmt = (
                select(SearchLogModel)
                .order_by(SearchLogModel.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            results = await s.scalars(stmt)
            return list(results)

    async def count(
        self,
        *,
        session: AsyncSession | None = None,
    ) -> int:
        async with self._session_scope(session) as s:
            stmt = select(func.count()).select_from(SearchLogModel)
            result = await s.scalar(stmt)
            return result or 0

    async def get_by_query_id(
        self,
        query_id: uuid.UUID,
        *,
        session: AsyncSession | None = None,
    ) -> SearchLogModel | None:
        async with self._session_scope(session) as s:
            stmt = select(SearchLogModel).where(
                SearchLogModel.query_id == query_id
            )
            result = await s.scalar(stmt)
            if result is None:
                return None
            assert isinstance(result, SearchLogModel)
            return result
