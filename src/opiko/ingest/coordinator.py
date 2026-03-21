"""Cross-store transactional coordinator for ingest writes."""

from __future__ import annotations

import contextlib
import traceback
import uuid
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Any

from loguru import logger
from opentelemetry import trace
from opentelemetry.trace import StatusCode
from sqlalchemy.ext.asyncio import AsyncSession

from opiko.ingest.db.pg_models import EmbeddingStatus, ErrorStep, FileType
from opiko.ingest.models import Chunk, Document, EmbeddedChunk, IngestError
from opiko.ingest.repositories.mongo_enrichment import MongoEnrichmentRepo
from opiko.ingest.repositories.mongo_metadata import MongoMetadataRepo
from opiko.ingest.repositories.object_store import BaseObjectStore
from opiko.ingest.repositories.pg_chunk import PgChunkRepo
from opiko.ingest.repositories.pg_document import PgDocumentRepo
from opiko.ingest.repositories.pg_job import PgJobRepo
from opiko.ingest.repositories.vector_store import BaseVectorStore
from opiko.shared.config import OpiKoSettings, qdrant_collection_name
from opiko.shared.exceptions import StoreError

_MIME_MAP: dict[FileType, str] = {
    FileType.pdf: "application/pdf",
    FileType.docx: (
        "application/vnd.openxmlformats-officedocument"
        ".wordprocessingml.document"
    ),
    FileType.markdown: "text/markdown",
    FileType.txt: "text/plain",
    FileType.html: "text/html",
    FileType.url: "text/html",
}

tracer = trace.get_tracer(__name__)


class StoreCoordinator:
    """Orchestrates transactional writes across PG, Mongo, and Vector Store.

    Ensures cross-store consistency via compensation semantics:
    PG writes first, then Mongo, then PG commit. On failure, PG
    auto-rollbacks and Mongo writes are compensated by deletion.
    """

    def __init__(
        self,
        pg_document_repo: PgDocumentRepo,
        pg_chunk_repo: PgChunkRepo,
        pg_job_repo: PgJobRepo,
        mongo_metadata_repo: MongoMetadataRepo,
        mongo_enrichment_repo: MongoEnrichmentRepo,
        vector_store: BaseVectorStore,
        settings: OpiKoSettings,
        object_store: BaseObjectStore | None = None,
    ) -> None:
        self._session_factory = pg_document_repo._factory
        self._doc_repo = pg_document_repo
        self._chunk_repo = pg_chunk_repo
        self._job_repo = pg_job_repo
        self._metadata_repo = mongo_metadata_repo
        self._enrichment_repo = mongo_enrichment_repo
        self._vector_store = vector_store
        self._settings = settings
        self._object_store = object_store

    async def ingest_document(
        self,
        doc: Document,
        chunks: list[Chunk],
        metadata: dict[str, Any],
        *,
        job_id: uuid.UUID | None = None,
    ) -> Document:
        """Write a document, its chunks, and metadata across all stores.

        Transaction flow:
        1. PG writes (document + chunks) — no commit yet
        2. Mongo metadata write
        3. PG commit
        On failure: compensation + optional job error recording.

        Returns the created Document.
        """
        with tracer.start_as_current_span(
            "store_coordinator.ingest_document",
        ) as span:
            span.set_attribute("document_id", str(doc.id))
            span.set_attribute("chunk_count", len(chunks))
            span.set_attribute("has_metadata", bool(metadata))

            session = self._session_factory()
            try:
                with tracer.start_as_current_span("store_coordinator.pg_write"):
                    created_doc = await self._doc_repo.create(doc, session=session)
                    await self._write_chunks(chunks, session)

                with tracer.start_as_current_span("store_coordinator.mongo_write"):
                    await self._metadata_repo.upsert(doc.id, metadata)

                await session.commit()

                # Archive raw file to object store (skip+log on failure)
                if self._object_store is not None and doc.raw_bytes is not None:
                    try:
                        filename = (
                            doc.original_filename
                            or PurePosixPath(doc.source).name
                        )
                        s3_key = (
                            f"documents/{doc.collection}/{doc.id}/{filename}"
                        )
                        content_type = _MIME_MAP.get(
                            doc.file_type, "application/octet-stream"
                        )
                        await self._object_store.put(
                            s3_key, doc.raw_bytes, content_type,
                        )
                        await self._doc_repo.update_s3_key(doc.id, s3_key)
                    except Exception:
                        logger.warning(
                            "S3 archival failed for {doc_id}, "
                            "document ingested without archive",
                            doc_id=doc.id,
                            exc_info=True,
                        )

                if job_id is not None:
                    try:
                        await self._job_repo.increment_stats(
                            job_id,
                            succeeded=1,
                        )
                    except Exception:
                        logger.warning(
                            "Failed to update job stats for {job_id}",
                            job_id=job_id,
                            exc_info=True,
                        )

                return created_doc
            except StoreError as exc:
                span.record_exception(exc)
                await self._compensate_document(doc.id, session)
                if job_id is not None:
                    try:
                        await self._job_repo.increment_stats(
                            job_id,
                            failed=1,
                        )
                    except Exception:
                        logger.warning(
                            "Failed to update job stats for {job_id}",
                            job_id=job_id,
                            exc_info=True,
                        )
                raise
            except Exception as exc:
                span.record_exception(exc)
                await self._compensate_document(doc.id, session)
                if job_id is not None:
                    try:
                        await self._job_repo.increment_stats(
                            job_id,
                            failed=1,
                        )
                    except Exception:
                        logger.warning(
                            "Failed to update job stats for {job_id}",
                            job_id=job_id,
                            exc_info=True,
                        )
                raise StoreError(
                    f"Failed to write document {doc.id}: {exc}",
                ) from exc
            finally:
                await session.close()

    async def ingest_batch(
        self,
        documents: list[tuple[Document, list[Chunk]]],
        *,
        job_id: uuid.UUID | None = None,
    ) -> tuple[list[Document], list[IngestError]]:
        """Ingest multiple documents with error collection.

        Failed documents are appended as IngestError; processing continues.
        """
        total_chunks = sum(len(chunks) for _, chunks in documents)

        with tracer.start_as_current_span(
            "store_coordinator.ingest_batch",
        ) as span:
            span.set_attribute("total_documents", len(documents))
            span.set_attribute("total_chunks", total_chunks)

            succeeded: list[Document] = []
            errors: list[IngestError] = []

            for doc, chunks in documents:
                try:
                    created = await self.ingest_document(
                        doc,
                        chunks,
                        doc.metadata,
                        job_id=job_id,
                    )
                    succeeded.append(created)
                except Exception as exc:
                    err = IngestError(
                        id=uuid.uuid4(),
                        job_id=job_id or uuid.uuid4(),
                        document_id=doc.id,
                        error_type=type(exc).__name__,
                        message=str(exc),
                        traceback=traceback.format_exc(),
                        step=ErrorStep.storing,
                        created_at=datetime.now(UTC),
                    )
                    errors.append(err)

            span.set_attribute("succeeded_count", len(succeeded))
            span.set_attribute("failed_count", len(errors))

            return succeeded, errors

    async def write_embeddings(
        self,
        embedded_chunks: list[EmbeddedChunk],
        collection: str,
        *,
        vector_collection: str | None = None,
    ) -> int:
        """Write embedded chunks to Qdrant and update PG status.

        Processes in batches of write_batch_size. Failed batches are
        marked as failed in PG; processing continues to the next batch.

        When *vector_collection* is provided it is used as the Qdrant
        collection name instead of deriving one from settings.  This
        allows per-request embedding model overrides to target the
        correct collection.

        Returns the count of successfully written chunks.
        """
        with tracer.start_as_current_span(
            "store_coordinator.write_embeddings",
        ) as span:
            span.set_attribute("chunk_count", len(embedded_chunks))
            span.set_attribute("collection", collection)

            batch_size = self._settings.write_batch_size
            written = 0

            for i in range(0, len(embedded_chunks), batch_size):
                batch = embedded_chunks[i : i + batch_size]
                batch_ids = [c.id for c in batch]

                try:
                    with tracer.start_as_current_span(
                        "store_coordinator.qdrant_write",
                    ):
                        await self._vector_store.upsert(batch, collection)

                    with tracer.start_as_current_span(
                        "store_coordinator.pg_embedding_status",
                    ):
                        await self._chunk_repo.update_embedding_status(
                            batch_ids,
                            EmbeddingStatus.completed,
                            model=collection,
                        )

                    written += len(batch)
                except Exception as exc:
                    span.record_exception(exc)
                    logger.warning(
                        "Embedding batch failed ({start}-{end}): {error}",
                        start=i,
                        end=i + len(batch),
                        error=str(exc),
                    )
                    with contextlib.suppress(Exception):
                        await self._chunk_repo.update_embedding_status(
                            batch_ids,
                            EmbeddingStatus.failed,
                        )

            return written

    async def delete_document(
        self,
        document_id: uuid.UUID,
        *,
        vector_collection: str | None = None,
    ) -> None:
        """Delete a document and all related data from all stores.

        When *vector_collection* is provided it is used directly as the
        Qdrant collection name; otherwise it is derived from settings.
        Order: fetch chunk IDs -> Qdrant delete -> Mongo enrichment delete ->
        Mongo metadata delete -> PG doc delete (cascades chunks).
        Each step is best-effort: failure logs a warning and continues.
        """
        with tracer.start_as_current_span(
            "store_coordinator.delete_document",
        ) as span:
            span.set_attribute("document_id", str(document_id))

            collection = vector_collection or qdrant_collection_name(
                self._settings.embedding_model,
            )
            chunks = await self._chunk_repo.get_by_document(document_id)
            chunk_ids = [c.id for c in chunks]

            if chunk_ids:
                try:
                    await self._vector_store.delete_by_ids(
                        chunk_ids,
                        collection,
                    )
                except Exception as exc:
                    logger.warning(
                        "Qdrant delete failed for document {doc_id}: {error}",
                        doc_id=document_id,
                        error=str(exc),
                    )

            # Delete archived file from object store
            if self._object_store is not None:
                doc = await self._doc_repo.get_by_id(document_id)
                if doc and doc.s3_key:
                    try:
                        await self._object_store.delete(doc.s3_key)
                    except Exception as exc:
                        logger.warning(
                            "S3 delete failed for {doc_id}: {error}",
                            doc_id=document_id,
                            error=str(exc),
                        )

            try:
                await self._enrichment_repo.delete_by_document(document_id)
            except Exception as exc:
                logger.warning(
                    "Mongo enrichment delete failed for {doc_id}: {error}",
                    doc_id=document_id,
                    error=str(exc),
                )

            try:
                await self._metadata_repo.delete(document_id)
            except Exception as exc:
                logger.warning(
                    "Mongo metadata delete failed for {doc_id}: {error}",
                    doc_id=document_id,
                    error=str(exc),
                )

            try:
                await self._doc_repo.delete(document_id)
            except Exception as exc:
                logger.warning(
                    "PG delete failed for {doc_id}: {error}",
                    doc_id=document_id,
                    error=str(exc),
                )

    async def _compensate_document(
        self,
        document_id: uuid.UUID,
        session: AsyncSession,
    ) -> None:
        """Roll back PG and compensate Mongo writes for a failed ingest."""
        with tracer.start_as_current_span(
            "store_coordinator.compensation",
        ) as span:
            span.set_attribute("document_id", str(document_id))
            span.set_status(StatusCode.ERROR)

            await session.rollback()
            with contextlib.suppress(Exception):
                await self._enrichment_repo.delete_by_document(document_id)
            with contextlib.suppress(Exception):
                await self._metadata_repo.delete(document_id)

    async def _write_chunks(
        self,
        chunks: list[Chunk],
        session: AsyncSession,
    ) -> None:
        """Insert chunks with adaptive batching."""
        if not chunks:
            return

        if len(chunks) < self._settings.write_batch_threshold:
            await self._chunk_repo.bulk_insert(chunks, session=session)
        else:
            batch_size = self._settings.write_batch_size
            for i in range(0, len(chunks), batch_size):
                batch = chunks[i : i + batch_size]
                await self._chunk_repo.bulk_insert(batch, session=session)
