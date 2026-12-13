"""PostgreSQL repository for pipeline run headers.

Persists and reconstructs only the header fields of a :class:`PipelineRun`.
The ``stages`` payload lives in MongoDB and is intentionally ignored here;
reconstructed runs always carry ``stages=[]``.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from opiko.ingest.repositories.pg_base import PgRepoBase
from opiko.pipeline.db.pg_models import PipelineRunModel
from opiko.pipeline.models import PipelineRun, RunStatus


class PgPipelineRunRepo(PgRepoBase):
    """CRUD operations for pipeline run headers in PostgreSQL."""

    async def insert(
        self,
        run: PipelineRun,
        *,
        session: AsyncSession | None = None,
    ) -> None:
        """Persist the header fields of *run* (the ``stages`` are ignored)."""
        model = PipelineRunModel(
            id=run.id,
            query=run.query,
            collection=run.collection,
            status=run.status.value,
            created_at=run.created_at,
            completed_at=run.completed_at,
            total_latency_ms=run.total_latency_ms,
            config=run.config,
            search_log_id=run.search_log_id,
            refine_log_id=run.refine_log_id,
        )
        async with self._session_scope(session) as s:
            s.add(model)
            await s.flush()

    async def get(
        self,
        run_id: uuid.UUID,
        *,
        session: AsyncSession | None = None,
    ) -> PipelineRun | None:
        """Reconstruct a run header by id; ``stages`` is always ``[]``."""
        async with self._session_scope(session) as s:
            stmt = select(PipelineRunModel).where(PipelineRunModel.id == run_id)
            model = await s.scalar(stmt)
            if model is None:
                return None
            return self._to_domain(model)

    async def list(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        session: AsyncSession | None = None,
    ) -> list[PipelineRun]:
        """Return run headers newest-first by ``created_at``."""
        async with self._session_scope(session) as s:
            stmt = (
                select(PipelineRunModel)
                .order_by(PipelineRunModel.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            results = await s.scalars(stmt)
            return [self._to_domain(m) for m in results]

    @staticmethod
    def _to_domain(model: PipelineRunModel) -> PipelineRun:
        return PipelineRun(
            id=model.id,
            query=model.query,
            collection=model.collection,
            status=RunStatus(model.status),
            created_at=model.created_at,
            completed_at=model.completed_at,
            total_latency_ms=model.total_latency_ms,
            config=model.config,
            stages=[],
            search_log_id=model.search_log_id,
            refine_log_id=model.refine_log_id,
        )


__all__ = ["PgPipelineRunRepo"]
