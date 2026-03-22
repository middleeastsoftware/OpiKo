"""Repository for persisting refine pipeline logs."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from opiko.refine.db.pg_models import RefineLogModel
from opiko.refine.models import RefineResult

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import async_sessionmaker


class PgRefineLogRepo:
    """Persist and query refine pipeline log entries in PostgreSQL."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def save(
        self,
        result: RefineResult,
        search_log_id: uuid.UUID | None = None,
    ) -> uuid.UUID:
        """Persist a refine result and return the log entry ID."""
        log_id = uuid.uuid4()
        entry = RefineLogModel(
            id=log_id,
            search_log_id=search_log_id,
            query_text=result.query_text,
            input_chunk_ids=[rc.chunk_id for rc in result.ranked_chunks]
            if result.ranked_chunks
            else None,
            input_scores=[rc.original_score for rc in result.ranked_chunks]
            if result.ranked_chunks
            else None,
            output_chunk_ids=[rc.chunk_id for rc in result.ranked_chunks]
            if result.ranked_chunks
            else None,
            output_rerank_scores=[
                rc.rerank_score if rc.rerank_score is not None else 0.0
                for rc in result.ranked_chunks
            ]
            if result.ranked_chunks
            else None,
            steps_applied=result.steps_applied,
            rerank_provider=next(
                (
                    s.split(":", 1)[1]
                    for s in result.steps_applied
                    if s.startswith("rerank:")
                ),
                None,
            ),
            input_count=result.input_count,
            output_count=result.output_count,
            latency_ms=result.latency_ms,
        )

        async with self._session_factory() as session:
            session.add(entry)
            await session.commit()

        return log_id

    async def get(self, log_id: uuid.UUID) -> RefineLogModel | None:
        """Fetch a single refine log entry by ID."""
        async with self._session_factory() as session:
            return await session.get(RefineLogModel, log_id)

    async def list_by_search(
        self,
        search_log_id: uuid.UUID,
    ) -> list[RefineLogModel]:
        """Fetch all refine log entries linked to a search log."""
        async with self._session_factory() as session:
            stmt = (
                select(RefineLogModel)
                .where(RefineLogModel.search_log_id == search_log_id)
                .order_by(RefineLogModel.created_at.desc())
            )
            result = await session.execute(stmt)
            return list(result.scalars().all())
