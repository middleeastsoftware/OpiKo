"""PostgreSQL repository for chunks."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import delete, exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from opiko.ingest.db.pg_models import (
    ChunkModel,
    DocumentModel,
    EmbeddingStatus,
    EnrichmentStatus,
)
from opiko.ingest.models import Chunk
from opiko.ingest.repositories.pg_base import PgRepoBase


class PgChunkRepo(PgRepoBase):
    """CRUD operations for chunks in PostgreSQL."""

    @staticmethod
    def _to_domain(model: ChunkModel) -> Chunk:
        return Chunk(
            id=model.id,
            document_id=model.document_id,
            content=model.content,
            chunk_index=model.chunk_index,
            total_chunks=0,
            content_hash=model.content_hash,
            section_title=model.section_title,
            page_number=model.page_number,
            parent_id=model.parent_id,
            embedding_status=model.embedding_status,
            enrichment_status=model.enrichment_status,
            created_at=model.created_at,
        )

    @staticmethod
    def _to_model(chunk: Chunk) -> ChunkModel:
        # Strip null bytes — PostgreSQL UTF-8 encoding rejects 0x00
        content = chunk.content.replace("\x00", "") if chunk.content else chunk.content
        section_title = (
            chunk.section_title.replace("\x00", "")
            if chunk.section_title
            else chunk.section_title
        )
        return ChunkModel(
            id=chunk.id,
            document_id=chunk.document_id,
            content=content,
            chunk_index=chunk.chunk_index,
            content_hash=chunk.content_hash,
            section_title=section_title,
            page_number=chunk.page_number,
            parent_id=chunk.parent_id,
            embedding_status=chunk.embedding_status,
            enrichment_status=chunk.enrichment_status,
        )

    async def bulk_insert(
        self, chunks: list[Chunk], *, session: AsyncSession | None = None
    ) -> None:
        async with self._session_scope(session) as s:
            models = [self._to_model(c) for c in chunks]
            s.add_all(models)
            await s.flush()

    async def get_by_document(
        self,
        document_id: uuid.UUID,
        *,
        session: AsyncSession | None = None,
    ) -> list[Chunk]:
        async with self._session_scope(session) as s:
            stmt = (
                select(ChunkModel)
                .where(ChunkModel.document_id == document_id)
                .order_by(ChunkModel.chunk_index)
            )
            results = await s.scalars(stmt)
            return [self._to_domain(r) for r in results]

    async def get_pending_embedding(
        self,
        *,
        collection: str | None = None,
        limit: int = 100,
        skip_parents: bool = False,
        session: AsyncSession | None = None,
    ) -> list[Chunk]:
        async with self._session_scope(session) as s:
            stmt = select(ChunkModel).where(
                ChunkModel.embedding_status == EmbeddingStatus.pending
            )
            if skip_parents:
                # Exclude chunks that are parents (referenced by other
                # chunks via parent_id).  Uses an aliased subquery so
                # SQLAlchemy doesn't confuse the two ChunkModel refs.
                from sqlalchemy.orm import aliased

                ChildChunk = aliased(ChunkModel)
                stmt = stmt.where(
                    ~exists(
                        select(ChildChunk.id).where(
                            ChildChunk.parent_id == ChunkModel.id
                        )
                    )
                )
            if collection is not None:
                stmt = stmt.join(
                    DocumentModel, ChunkModel.document_id == DocumentModel.id
                ).where(DocumentModel.collection == collection)
            stmt = stmt.order_by(ChunkModel.created_at).limit(limit)
            results = await s.scalars(stmt)
            return [self._to_domain(r) for r in results]

    async def get_pending_enrichment(
        self,
        *,
        collection: str | None = None,
        limit: int = 100,
        session: AsyncSession | None = None,
    ) -> list[Chunk]:
        async with self._session_scope(session) as s:
            stmt = select(ChunkModel).where(
                ChunkModel.enrichment_status.in_(
                    [EnrichmentStatus.pending, EnrichmentStatus.failed]
                )
            )
            if collection is not None:
                stmt = stmt.join(
                    DocumentModel, ChunkModel.document_id == DocumentModel.id
                ).where(DocumentModel.collection == collection)
            stmt = stmt.order_by(ChunkModel.created_at).limit(limit)
            results = await s.scalars(stmt)
            return [self._to_domain(r) for r in results]

    async def update_embedding_status(
        self,
        ids: list[uuid.UUID],
        status: EmbeddingStatus,
        *,
        model: str | None = None,
        session: AsyncSession | None = None,
    ) -> None:
        async with self._session_scope(session) as s:
            values: dict[str, object] = {"embedding_status": status}
            if model is not None:
                values["embedding_model"] = model
            stmt = update(ChunkModel).where(ChunkModel.id.in_(ids)).values(**values)
            await s.execute(stmt)

    async def update_enrichment_status(
        self,
        ids: list[uuid.UUID],
        status: EnrichmentStatus,
        *,
        session: AsyncSession | None = None,
    ) -> None:
        async with self._session_scope(session) as s:
            stmt = (
                update(ChunkModel)
                .where(ChunkModel.id.in_(ids))
                .values(enrichment_status=status)
            )
            await s.execute(stmt)

    async def reset_all_embedding_status(
        self,
        *,
        session: AsyncSession | None = None,
    ) -> int:
        """Reset all chunks to pending embedding status."""
        async with self._session_scope(session) as s:
            stmt = update(ChunkModel).values(
                embedding_status=EmbeddingStatus.pending,
                embedding_model=None,
            )
            result = await s.execute(stmt)
            return int(result.rowcount)  # type: ignore[attr-defined]

    async def reset_all_enrichment_status(
        self,
        *,
        session: AsyncSession | None = None,
    ) -> int:
        """Reset all chunks to pending enrichment status."""
        async with self._session_scope(session) as s:
            stmt = update(ChunkModel).values(enrichment_status=EnrichmentStatus.pending)
            result = await s.execute(stmt)
            return int(result.rowcount)  # type: ignore[attr-defined]

    async def get_by_ids_with_documents(
        self,
        chunk_ids: list[uuid.UUID],
        *,
        session: AsyncSession | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch chunks joined with their parent document info."""
        if not chunk_ids:
            return []
        async with self._session_scope(session) as s:
            stmt = (
                select(
                    ChunkModel.id,
                    ChunkModel.document_id,
                    ChunkModel.content,
                    ChunkModel.chunk_index,
                    ChunkModel.section_title,
                    ChunkModel.page_number,
                    ChunkModel.content_hash,
                    ChunkModel.parent_id,
                    DocumentModel.source,
                    DocumentModel.file_type,
                )
                .join(DocumentModel, ChunkModel.document_id == DocumentModel.id)
                .where(ChunkModel.id.in_(chunk_ids))
            )
            rows = await s.execute(stmt)
            return [dict(row._mapping) for row in rows]

    async def get_parents(
        self,
        parent_ids: list[uuid.UUID],
        *,
        session: AsyncSession | None = None,
    ) -> dict[uuid.UUID, str]:
        """Fetch parent chunk content by IDs.

        Returns:
            Mapping of parent_id to content text.
        """
        if not parent_ids:
            return {}
        async with self._session_scope(session) as s:
            stmt = select(ChunkModel.id, ChunkModel.content).where(
                ChunkModel.id.in_(parent_ids)
            )
            result = await s.execute(stmt)
            return {row.id: row.content for row in result.all()}

    async def delete_by_document(
        self,
        document_id: uuid.UUID,
        *,
        session: AsyncSession | None = None,
    ) -> int:
        async with self._session_scope(session) as s:
            stmt = delete(ChunkModel).where(ChunkModel.document_id == document_id)
            result = await s.execute(stmt)
            return int(result.rowcount)  # type: ignore[attr-defined]
