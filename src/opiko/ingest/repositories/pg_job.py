"""PostgreSQL repository for ingest jobs and errors."""

from __future__ import annotations

import builtins
import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import func

from opiko.ingest.db.pg_models import (
    IngestErrorModel,
    IngestJobModel,
    JobStatus,
)
from opiko.ingest.models import IngestError, IngestJob
from opiko.ingest.repositories.pg_base import PgRepoBase


class PgJobRepo(PgRepoBase):
    """CRUD operations for ingest jobs in PostgreSQL."""

    @staticmethod
    def _job_to_domain(model: IngestJobModel) -> IngestJob:
        return IngestJob(
            id=model.id,
            status=model.status,
            collection=model.collection,
            profile=model.profile,
            total_docs=model.total_docs,
            succeeded=model.succeeded,
            failed=model.failed,
            skipped=model.skipped,
            started_at=model.started_at,
            completed_at=model.completed_at,
            duration_seconds=model.duration_seconds,
        )

    @staticmethod
    def _job_to_model(job: IngestJob) -> IngestJobModel:
        return IngestJobModel(
            id=job.id,
            status=job.status,
            collection=job.collection,
            profile=job.profile,
            total_docs=job.total_docs,
            succeeded=job.succeeded,
            failed=job.failed,
            skipped=job.skipped,
            completed_at=job.completed_at,
            duration_seconds=job.duration_seconds,
        )

    @staticmethod
    def _error_to_domain(model: IngestErrorModel) -> IngestError:
        return IngestError(
            id=model.id,
            job_id=model.job_id,
            document_id=model.document_id,
            error_type=model.error_type,
            message=model.message,
            traceback=model.traceback,
            step=model.step,
            created_at=model.created_at,
        )

    @staticmethod
    def _error_to_model(err: IngestError) -> IngestErrorModel:
        return IngestErrorModel(
            id=err.id,
            job_id=err.job_id,
            document_id=err.document_id,
            error_type=err.error_type,
            message=err.message,
            traceback=err.traceback,
            step=err.step,
        )

    async def create(
        self, job: IngestJob, *, session: AsyncSession | None = None
    ) -> IngestJob:
        async with self._session_scope(session) as s:
            model = self._job_to_model(job)
            s.add(model)
            await s.flush()
            await s.refresh(model)
            return self._job_to_domain(model)

    async def get_by_id(
        self, id: uuid.UUID, *, session: AsyncSession | None = None
    ) -> IngestJob | None:
        async with self._session_scope(session) as s:
            result = await s.get(IngestJobModel, id)
            return self._job_to_domain(result) if result else None

    async def update_stats(
        self,
        id: uuid.UUID,
        *,
        total_docs: int | None = None,
        succeeded: int | None = None,
        failed: int | None = None,
        skipped: int | None = None,
        status: JobStatus | None = None,
        completed_at: object | None = None,
        duration_seconds: float | None = None,
        session: AsyncSession | None = None,
    ) -> None:
        async with self._session_scope(session) as s:
            values: dict[str, object] = {}
            if total_docs is not None:
                values["total_docs"] = total_docs
            if succeeded is not None:
                values["succeeded"] = succeeded
            if failed is not None:
                values["failed"] = failed
            if skipped is not None:
                values["skipped"] = skipped
            if status is not None:
                values["status"] = status
            if completed_at is not None:
                values["completed_at"] = completed_at
            if duration_seconds is not None:
                values["duration_seconds"] = duration_seconds
            if values:
                stmt = (
                    update(IngestJobModel)
                    .where(IngestJobModel.id == id)
                    .values(**values)
                )
                await s.execute(stmt)

    async def increment_stats(
        self,
        id: uuid.UUID,
        *,
        succeeded: int = 0,
        failed: int = 0,
        skipped: int = 0,
        session: AsyncSession | None = None,
    ) -> None:
        """Atomically increment job stat counters using SQL-level arithmetic."""
        async with self._session_scope(session) as s:
            values: dict[str, object] = {}
            if succeeded:
                values["succeeded"] = IngestJobModel.succeeded + succeeded
            if failed:
                values["failed"] = IngestJobModel.failed + failed
            if skipped:
                values["skipped"] = IngestJobModel.skipped + skipped
            if values:
                stmt = (
                    update(IngestJobModel)
                    .where(IngestJobModel.id == id)
                    .values(**values)
                )
                await s.execute(stmt)

    async def list(
        self,
        *,
        collection: str | None = None,
        limit: int = 50,
        offset: int = 0,
        session: AsyncSession | None = None,
    ) -> builtins.list[IngestJob]:
        async with self._session_scope(session) as s:
            stmt = select(IngestJobModel).order_by(
                IngestJobModel.started_at.desc()
            )
            if collection is not None:
                stmt = stmt.where(IngestJobModel.collection == collection)
            stmt = stmt.limit(limit).offset(offset)
            results = await s.scalars(stmt)
            return [self._job_to_domain(r) for r in results]

    async def record_error(
        self, error: IngestError, *, session: AsyncSession | None = None
    ) -> IngestError:
        async with self._session_scope(session) as s:
            model = self._error_to_model(error)
            s.add(model)
            await s.flush()
            await s.refresh(model)
            return self._error_to_domain(model)

    async def get_errors(
        self,
        job_id: uuid.UUID,
        *,
        session: AsyncSession | None = None,
    ) -> builtins.list[IngestError]:
        async with self._session_scope(session) as s:
            stmt = (
                select(IngestErrorModel)
                .where(IngestErrorModel.job_id == job_id)
                .order_by(IngestErrorModel.created_at)
            )
            results = await s.scalars(stmt)
            return [self._error_to_domain(r) for r in results]

    async def get_failed_doc_ids(
        self,
        job_id: uuid.UUID,
        *,
        session: AsyncSession | None = None,
    ) -> builtins.list[uuid.UUID]:
        async with self._session_scope(session) as s:
            stmt = (
                select(IngestErrorModel.document_id)
                .where(IngestErrorModel.job_id == job_id)
                .where(IngestErrorModel.document_id.is_not(None))
                .distinct()
            )
            results = await s.scalars(stmt)
            return [r for r in results if r is not None]

    async def cancel_job(
        self,
        job_id: uuid.UUID,
        *,
        session: AsyncSession | None = None,
    ) -> bool:
        """Cancel a running/queued job. Returns True if successfully cancelled."""
        async with self._session_scope(session) as s:
            result = await s.execute(
                update(IngestJobModel)
                .where(
                    IngestJobModel.id == job_id,
                    IngestJobModel.status.in_(
                        [JobStatus.queued, JobStatus.running]
                    ),
                )
                .values(
                    status=JobStatus.cancelled,
                    completed_at=func.now(),
                )
            )
            return result.rowcount > 0
