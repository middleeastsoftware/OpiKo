"""Background job for embedding pending chunks."""

from __future__ import annotations

import logging
import uuid

from loguru import logger
from opentelemetry import trace
from tenacity import (
    before_sleep_log,
    retry,
    stop_after_attempt,
    wait_exponential_jitter,
)

from opiko.ingest.db.pg_models import EmbeddingStatus
from opiko.ingest.embeddings.base import BaseEmbedder
from opiko.ingest.models import Chunk, EmbeddedChunk
from opiko.ingest.repositories.pg_chunk import PgChunkRepo
from opiko.ingest.repositories.pg_document import PgDocumentRepo
from opiko.ingest.repositories.vector_store import (
    BaseVectorStore,
)
from opiko.shared.config import OpiKoSettings, qdrant_collection_name
from opiko.shared.settings_resolver import SettingsResolver

tracer = trace.get_tracer(__name__)

# stdlib logger for tenacity's before_sleep_log callback
_retry_logger = logging.getLogger("opiko.ingest.jobs.embed_job")


class EmbedJob:
    """Polls pending chunks, embeds, and upserts to vector store."""

    def __init__(
        self,
        embedder: BaseEmbedder,
        chunk_repo: PgChunkRepo,
        vector_store: BaseVectorStore,
        settings: OpiKoSettings | SettingsResolver,
        doc_repo: PgDocumentRepo | None = None,
    ) -> None:
        self._embedder = embedder
        self._chunk_repo = chunk_repo
        self._vector_store = vector_store
        self._settings = settings
        self._doc_repo = doc_repo

    async def run(self) -> int:
        """Embed all pending chunks. Returns total embedded."""
        collection = qdrant_collection_name(
            self._embedder.model_name,
        )
        await self._ensure_collection(collection)

        # Skip parent chunks when parent-child chunking is enabled.
        # Parent chunks exist only to provide broader context during
        # retrieval and should not be embedded or searched.
        skip_parents = self._settings.chunking_parent_child_enabled

        total = 0
        batch_size = self._settings.embedding_batch_size

        while True:
            chunks = await self._chunk_repo.get_pending_embedding(
                limit=batch_size,
                skip_parents=skip_parents,
            )
            if not chunks:
                break

            embedded = await self._process_batch(
                chunks,
                collection,
            )
            total += embedded

        logger.info(
            "Embed job complete: {total} chunks embedded",
            total=total,
        )
        return total

    async def _process_batch(
        self,
        chunks: list[Chunk],
        collection: str,
    ) -> int:
        """Embed and upsert a batch of chunks."""
        ids = [c.id for c in chunks]

        with tracer.start_as_current_span(
            "ingest.embed.batch",
        ) as span:
            span.set_attribute("batch.size", len(chunks))

            await self._chunk_repo.update_embedding_status(
                ids,
                EmbeddingStatus.processing,
            )

            try:
                texts = [c.content for c in chunks]
                vectors = await self._embed_with_retry(texts)

                # Resolve per-chunk collection from their parent document
                doc_collections: dict[uuid.UUID, str] = {}
                if self._doc_repo:
                    doc_ids = list({c.document_id for c in chunks})
                    doc_collections = await self._doc_repo.get_collections_by_ids(
                        doc_ids,
                    )

                embedded_chunks = [
                    EmbeddedChunk(
                        **{
                            **c.model_dump(),
                            "embedding": vec,
                            "embedding_model": self._embedder.model_name,
                            "collection": doc_collections.get(c.document_id, "default"),
                        },
                    )
                    for c, vec in zip(chunks, vectors, strict=True)
                ]

                await self._vector_store.upsert(
                    embedded_chunks,
                    collection,
                )

                await self._chunk_repo.update_embedding_status(
                    ids,
                    EmbeddingStatus.completed,
                    model=self._embedder.model_name,
                )

                return len(chunks)

            except Exception:
                await self._chunk_repo.update_embedding_status(
                    ids,
                    EmbeddingStatus.failed,
                )
                raise

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential_jitter(initial=1, max=10),
        before_sleep=before_sleep_log(
            _retry_logger,
            logging.WARNING,
        ),
        reraise=True,
    )
    async def _embed_with_retry(
        self,
        texts: list[str],
    ) -> list[list[float]]:
        """Embed texts with retry on transient failures."""
        return await self._embedder.embed(texts)

    async def _ensure_collection(
        self,
        collection: str,
    ) -> None:
        """Create vector collection if it doesn't exist."""
        exists = await self._vector_store.collection_exists(
            collection,
        )
        if not exists:
            await self._vector_store.create_collection(
                collection,
                self._embedder.dimensions,
            )

    async def reset_for_model_switch(
        self,
        old_model: str | None = None,
    ) -> None:
        """Delete old collection and reset chunk statuses."""
        if old_model:
            collection = qdrant_collection_name(old_model)
            try:
                await self._vector_store.delete_collection(
                    collection,
                )
            except Exception:
                logger.warning(
                    "Could not delete collection {col}",
                    col=collection,
                )

        count = await self._chunk_repo.reset_all_embedding_status()
        logger.info(
            "Reset {count} chunks to pending",
            count=count,
        )
