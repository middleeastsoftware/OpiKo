"""Streaming ingestion pipeline."""

from __future__ import annotations

import asyncio
import contextlib
import traceback
import uuid
from datetime import UTC, datetime
from pathlib import Path

from loguru import logger
from opentelemetry import trace

from opiko.ingest.chunking.base import BaseChunker
from opiko.ingest.cleaning.base import BaseCleaner
from opiko.ingest.coordinator import StoreCoordinator
from opiko.ingest.db.pg_models import (
    DocumentStatus,
    ErrorStep,
    JobStatus,
    SourceType,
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
        post_ingest_hooks: list | None = None,
    ) -> None:
        self._registry = registry
        self._default_chunker = chunker
        self._coordinator = coordinator
        self._doc_repo = doc_repo
        self._job_repo = job_repo
        self._settings = settings
        self._cancelled = False
        self._post_ingest_hooks: list = post_ingest_hooks or []

    def cancel(self) -> None:
        """Signal the pipeline to stop processing new documents."""
        self._cancelled = True

    @property
    def is_cancelled(self) -> bool:
        """Whether the pipeline has been cancelled."""
        return self._cancelled

    def _get_cleaner(
        self,
        profile: SourceProfile | None,
        cleaning_override: dict[str, object] | None = None,
    ) -> BaseCleaner | None:
        """Return override / profile-specific cleaner or the default.

        Resolution order:
          1. Explicit ``cleaning_override`` dict (per-request from Saga)
          2. Profile cleaning config
          3. Default cleaner (from settings)
        """
        from opiko.ingest.cleaning.factory import get_cleaner
        from opiko.ingest.models import CleaningConfig

        if cleaning_override:
            cleaner_config = CleaningConfig(
                strategy=cleaning_override.get("strategy", "whitespace_normalizer"),
                preserve_links=cleaning_override.get("preserve_links", False),
                preserve_tables=cleaning_override.get("preserve_tables", False),
                collapse_newlines=cleaning_override.get("collapse_newlines", True),
                trim=cleaning_override.get("trim", True),
                header_lines=cleaning_override.get("header_lines", 0),
                footer_lines=cleaning_override.get("footer_lines", 0),
            )
            return get_cleaner(config=cleaner_config)
        if profile is not None and profile.cleaning is not None:
            return get_cleaner(config=profile.cleaning)
        return get_cleaner(settings=self._settings)

    def _get_chunker(
        self,
        profile: SourceProfile | None,
        chunking_override: dict[str, object] | None = None,
    ) -> BaseChunker:
        """Return override / profile-specific chunker or the default.

        Resolution order:
          1. Explicit ``chunking_override`` dict (per-request from Saga)
          2. Profile chunking config
          3. Default chunker (from settings)
        """
        if chunking_override:
            from opiko.ingest.chunking.factory import get_chunker
            from opiko.ingest.models import ChunkingConfig

            chunker_config = ChunkingConfig(
                strategy=chunking_override.get("strategy", "recursive"),
                chunk_size=chunking_override.get("chunk_size", 512),
                chunk_overlap=chunking_override.get("chunk_overlap", 50),
            )
            return get_chunker(config=chunker_config)
        if profile is not None and profile.chunking is not None:
            from opiko.ingest.chunking.factory import get_chunker

            return get_chunker(config=profile.chunking)
        return self._default_chunker

    @staticmethod
    def _detect_source_type(source: str) -> SourceType:
        """Auto-detect source type from the source string."""
        if source.startswith(("http://", "https://")):
            return SourceType.url
        if source.startswith("s3://"):
            return SourceType.s3
        return SourceType.path

    async def run(
        self,
        source: str,
        profile: SourceProfile | None = None,
        collection: str = "default",
        *,
        source_type: SourceType | None = None,
        original_filename: str | None = None,
        file_size_bytes: int | None = None,
        embedding_override: dict[str, object] | None = None,
        chunking_override: dict[str, object] | None = None,
        cleaning_override: dict[str, object] | None = None,
    ) -> IngestReport:
        """Run the ingest pipeline on *source*."""
        with tracer.start_as_current_span("ingest.pipeline.run"):
            started = datetime.now(UTC)
            job = IngestJob(
                id=uuid.uuid4(),
                status=JobStatus.running,
                collection=collection,
                profile=profile.name if profile else None,
                started_at=started,
            )
            job = await self._job_repo.create(job)

            sources = self._discover_sources(source)
            await self._job_repo.update_stats(
                job.id,
                total_docs=len(sources),
            )

            resolved_source_type = source_type or self._detect_source_type(
                source,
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
                if self._cancelled:
                    skipped += 1
                    return
                async with sem:
                    result = await self._process_source(
                        src,
                        job.id,
                        profile,
                        collection,
                        source_type=resolved_source_type,
                        original_filename=original_filename,
                        file_size_bytes=file_size_bytes,
                        embedding_override=embedding_override,
                        chunking_override=chunking_override,
                        cleaning_override=cleaning_override,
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

    async def _run_hook_safe(
        self, hook, source: str, content: str, report: IngestReport | None,
    ) -> None:
        """Run a single post-ingest hook, catching all exceptions."""
        try:
            await hook(source, content, report)
        except Exception:
            logger.exception("Post-ingest hook failed for source={src}", src=source)

    async def _process_source(
        self,
        source: str,
        job_id: uuid.UUID,
        profile: SourceProfile | None,
        collection: str = "default",
        *,
        source_type: SourceType | None = None,
        original_filename: str | None = None,
        file_size_bytes: int | None = None,
        embedding_override: dict[str, object] | None = None,
        chunking_override: dict[str, object] | None = None,
        cleaning_override: dict[str, object] | None = None,
    ) -> str | IngestError:
        """Process a single source. Returns 'succeeded'/'skipped' or error."""
        try:
            loader = self._registry.get_loader(source)
            doc = await loader.load(source)

            # Use original filename as source if provided
            if original_filename:
                doc = doc.model_copy(update={"source": original_filename})

            # --- Cleaning step (before dedup and chunking) ---
            cleaner = self._get_cleaner(profile, cleaning_override)
            if cleaner:
                doc = doc.model_copy(
                    update={"content": await cleaner.clean(doc.content)},
                )

            existing = await self._doc_repo.get_by_hash(
                doc.content_hash,
                collection=collection,
            )
            if existing is not None:
                logger.info(
                    "Skipping duplicate: {source}",
                    source=source,
                )
                return "skipped"

            chunker = self._get_chunker(profile, chunking_override)
            chunks = await chunker.chunk(doc)

            update: dict[str, object] = {
                "status": DocumentStatus.storing,
                "total_chunks": len(chunks),
                "collection": collection,
                "profile": (profile.name if profile else None),
            }
            if source_type is not None:
                update["source_type"] = source_type
            if original_filename is not None:
                update["original_filename"] = original_filename
            if file_size_bytes is not None:
                update["file_size_bytes"] = file_size_bytes

            doc = doc.model_copy(update=update)

            # Attach embedding override to metadata so downstream embed
            # jobs can honour per-request embedding configuration.
            ingest_metadata = dict(doc.metadata)
            if embedding_override:
                ingest_metadata["_embedding_override"] = embedding_override

            await self._coordinator.ingest_document(
                doc,
                chunks,
                ingest_metadata,
            )

            await self._doc_repo.update_status(
                doc.id,
                DocumentStatus.completed,
            )

            if self._post_ingest_hooks:
                await asyncio.gather(
                    *[
                        self._run_hook_safe(hook, source, doc.content, None)
                        for hook in self._post_ingest_hooks
                    ],
                    return_exceptions=True,
                )

            logger.info(
                "Ingested {source} ({chunks} chunks)",
                source=source,
                chunks=len(chunks),
            )
            return "succeeded"

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error(
                "Failed to ingest {source}: {error}",
                source=source,
                error=str(exc),
            )
            # Mark document as failed if we got past loading
            if "doc" in dir():
                with contextlib.suppress(Exception):
                    await self._doc_repo.update_status(
                        doc.id,
                        DocumentStatus.failed,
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
