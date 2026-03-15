"""Base class for PostgreSQL repositories."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from opiko.ingest.db.pg_session import get_session


class PgRepoBase:
    """Base class for PostgreSQL repositories."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    @asynccontextmanager
    async def _session_scope(
        self, session: AsyncSession | None = None
    ) -> AsyncGenerator[AsyncSession]:
        if session is not None:
            yield session
        else:
            async with get_session(self._factory) as s:
                yield s
