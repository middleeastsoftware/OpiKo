"""Cross-store transactional coordinator for ingest writes."""

from __future__ import annotations

import contextlib
import uuid
from typing import Any

from opentelemetry import trace
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from opiko.ingest.models import Chunk, Document
from opiko.ingest.repositories.mongo_enrichment import MongoEnrichmentRepo
from opiko.ingest.repositories.mongo_metadata import MongoMetadataRepo
from opiko.ingest.repositories.pg_chunk import PgChunkRepo
from opiko.ingest.repositories.pg_document import PgDocumentRepo
from opiko.ingest.repositories.vector_store import BaseVectorStore
from opiko.shared.config import OpiKoSettings
from opiko.shared.exceptions import StoreError

tracer = trace.get_tracer(__name__)


class StoreCoordinator:
    """Orchestrates transactional writes across PG, Mongo, and Vector Store.

    Ensures cross-store consistency via compensation semantics:
    PG writes first, then Mongo, then PG commit. On failure, PG
    auto-rollbacks and Mongo writes are compensated by deletion.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        doc_repo: PgDocumentRepo,
        chunk_repo: PgChunkRepo,
        metadata_repo: MongoMetadataRepo,
        enrichment_repo: MongoEnrichmentRepo,
        vector_store: BaseVectorStore,
        settings: OpiKoSettings,
    ) -> None:
        self._session_factory = session_factory
        self._doc_repo = doc_repo
        self._chunk_repo = chunk_repo
        self._metadata_repo = metadata_repo
        self._enrichment_repo = enrichment_repo
        self._vector_store = vector_store
        self._settings = settings

    async def write_document(
        self,
        doc: Document,
        chunks: list[Chunk],
        metadata: dict[str, Any],
    ) -> None:
        """Write a document, its chunks, and metadata across all stores.

        Transaction flow:
        1. PG writes (document + chunks) — no commit yet
        2. Mongo metadata write
        3. PG commit
        On failure: PG rollback + compensating Mongo delete.
        """
        with tracer.start_as_current_span(
            "ingest.coordinator.write_document"
        ) as span:
            span.set_attribute("document.id", str(doc.id))
            span.set_attribute("chunks.count", len(chunks))

            session = self._session_factory()
            try:
                await self._doc_repo.create(doc, session=session)
                await self._write_chunks(chunks, session)

                await self._metadata_repo.upsert(doc.id, metadata)

                await session.commit()
            except StoreError:
                await session.rollback()
                with contextlib.suppress(Exception):
                    await self._metadata_repo.delete(doc.id)
                raise
            except Exception as exc:
                await session.rollback()
                with contextlib.suppress(Exception):
                    await self._metadata_repo.delete(doc.id)
                raise StoreError(
                    f"Failed to write document {doc.id}: {exc}"
                ) from exc
            finally:
                await session.close()

    async def delete_document(self, document_id: uuid.UUID) -> None:
        """Delete a document and all related data from all stores.

        Order: fetch chunk IDs, delete from vector store, delete from
        Mongo (enrichments then metadata), delete from PG (cascades chunks).
        """
        with tracer.start_as_current_span(
            "ingest.coordinator.delete_document"
        ) as span:
            span.set_attribute("document.id", str(document_id))

            chunks = await self._chunk_repo.get_by_document(document_id)
            chunk_ids = [c.id for c in chunks]

            span.set_attribute("chunks.count", len(chunk_ids))

            if chunk_ids:
                with contextlib.suppress(Exception):
                    await self._vector_store.delete_by_ids(
                        chunk_ids, self._settings.embedding_model
                    )

            await self._enrichment_repo.delete_by_document(document_id)
            await self._metadata_repo.delete(document_id)
            await self._doc_repo.delete(document_id)

    async def update_document(
        self,
        doc: Document,
        chunks: list[Chunk],
        metadata: dict[str, Any],
    ) -> None:
        """Update a document by deleting old data and writing fresh."""
        with tracer.start_as_current_span(
            "ingest.coordinator.update_document"
        ) as span:
            span.set_attribute("document.id", str(doc.id))
            span.set_attribute("chunks.count", len(chunks))

            await self.delete_document(doc.id)
            await self.write_document(doc, chunks, metadata)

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
