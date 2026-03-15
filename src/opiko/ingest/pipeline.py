"""Streaming ingestion pipeline."""

from __future__ import annotations

import asyncio
import traceback
import uuid
from datetime import UTC, datetime
from pathlib import Path

from loguru import logger
from opentelemetry import trace

from opiko.ingest.chunking.base import BaseChunker
from opiko.ingest.coordinator import StoreCoordinator
from opiko.ingest.db.pg_models import (
    DocumentStatus,
    ErrorStep,
    JobStatus,
)
from opiko.ingest.loaders.registry import LoaderRegistry
from opiko.ingest.models import (
    IngestError,
    IngestJob,
    IngestReport,
    SourceProfile,
)
from opiko.ingest.repositories.pg_document import PgDocumentRepo
from opiko.ingest.repositories.pg_job import PgJobRepo
from opiko.shared.config import OpiKoSettings

tracer = trace.get_tracer(__name__)


class IngestPipeline:
    """Orchestrates the full document ingestion flow."""

    def __init__(
        self,
        registry: LoaderRegistry,
        chunker: BaseChunker,
        coordinator: StoreCoordinator,
        doc_repo: PgDocumentRepo,
        job_repo: PgJobRepo,
        settings: OpiKoSettings,
    ) -> None:
        self._registry = registry
        self._chunker = chunker
        self._coordinator = coordinator
        self._doc_repo = doc_repo
        self._job_repo = job_repo
        self._settings = settings

    async def run(
        self,
        source: str,
        profile: SourceProfile | None = None,
    ) -> IngestReport:
        """Run the ingest pipeline on *source*."""
        with tracer.start_as_current_span("ingest.pipeline.run"):
            started = datetime.now(UTC)
            job = IngestJob(
                id=uuid.uuid4(),
                status=JobStatus.running,
                profile=profile.name if profile else None,
                started_at=started,
            )
            job = await self._job_repo.create(job)

            sources = self._discover_sources(source)
            await self._job_repo.update_stats(
                job.id, total_docs=len(sources),
            )

            sem = asyncio.Semaphore(
                self._settings.pipeline_concurrency,
            )
            errors: list[IngestError] = []
            succeeded = 0
            skipped = 0
            failed = 0

            async def _process(src: str) -> None:
                nonlocal succeeded, skipped, failed
                async with sem:
                    result = await self._process_source(
                        src, job.id, profile,
                    )
                    if result == "succeeded":
                        succeeded += 1
                    elif result == "skipped":
                        skipped += 1
                    elif isinstance(result, IngestError):
                        failed += 1
                        errors.append(result)

            await asyncio.gather(
                *[_process(s) for s in sources],
            )

            completed = datetime.now(UTC)
            duration = (completed - started).total_seconds()

            if failed == len(sources):
                final_status = JobStatus.failed
            elif failed > 0:
                final_status = JobStatus.partial
            else:
                final_status = JobStatus.completed

            await self._job_repo.update_stats(
                job.id,
                succeeded=succeeded,
                failed=failed,
                skipped=skipped,
                status=final_status,
                completed_at=completed,
                duration_seconds=duration,
            )

            final_job = await self._job_repo.get_by_id(job.id)
            assert final_job is not None
            return IngestReport(job=final_job, errors=errors)

    def _discover_sources(self, source: str) -> list[str]:
        """Resolve source to individual file paths or URIs."""
        if source.startswith(
            ("http://", "https://", "s3://"),
        ):
            return [source]

        path = Path(source)
        if path.is_file():
            return [str(path)]

        if path.is_dir():
            found: list[str] = []
            for child in sorted(path.rglob("*")):
                if child.is_file() and self._registry.supports(
                    str(child),
                ):
                    found.append(str(child))
            return found

        return [source]

    async def _process_source(
        self,
        source: str,
        job_id: uuid.UUID,
        profile: SourceProfile | None,
    ) -> str | IngestError:
        """Process a single source. Returns 'succeeded'/'skipped' or error."""
        try:
            loader = self._registry.get_loader(source)
            doc = await loader.load(source)

            existing = await self._doc_repo.get_by_hash(
                doc.content_hash,
            )
            if existing is not None:
                logger.info(
                    "Skipping duplicate: {source}",
                    source=source,
                )
                return "skipped"

            chunks = await self._chunker.chunk(doc)

            doc = doc.model_copy(
                update={
                    "status": DocumentStatus.storing,
                    "total_chunks": len(chunks),
                    "profile": (
                        profile.name if profile else None
                    ),
                },
            )

            await self._coordinator.write_document(
                doc, chunks, doc.metadata,
            )

            await self._doc_repo.update_status(
                doc.id, DocumentStatus.completed,
            )

            logger.info(
                "Ingested {source} ({chunks} chunks)",
                source=source,
                chunks=len(chunks),
            )
            return "succeeded"

        except Exception as exc:
            logger.error(
                "Failed to ingest {source}: {error}",
                source=source,
                error=str(exc),
            )
            error = IngestError(
                id=uuid.uuid4(),
                job_id=job_id,
                error_type=type(exc).__name__,
                message=str(exc),
                traceback=traceback.format_exc(),
                step=ErrorStep.loading,
                created_at=datetime.now(UTC),
            )
            await self._job_repo.record_error(error)
            return error
