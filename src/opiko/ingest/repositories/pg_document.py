"""PostgreSQL repository for documents."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from opiko.ingest.db.pg_models import DocumentModel, DocumentStatus
from opiko.ingest.models import Document
from opiko.ingest.repositories.pg_base import PgRepoBase


class PgDocumentRepo(PgRepoBase):
    """CRUD operations for documents in PostgreSQL."""

    @staticmethod
    def _to_domain(model: DocumentModel) -> Document:
        return Document(
            id=model.id,
            source=model.source,
            content="",
            file_type=model.file_type,
            content_hash=model.content_hash,
            metadata={},
            status=model.status,
            total_chunks=model.total_chunks,
            collection=model.collection,
            profile=model.profile,
            source_type=model.source_type,
            original_filename=model.original_filename,
            file_size_bytes=model.file_size_bytes,
            s3_key=model.s3_key,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    @staticmethod
    def _to_model(doc: Document) -> DocumentModel:
        return DocumentModel(
            id=doc.id,
            source=doc.source,
            file_type=doc.file_type,
            content_hash=doc.content_hash,
            status=doc.status,
            total_chunks=doc.total_chunks,
            collection=doc.collection,
            profile=doc.profile,
            source_type=doc.source_type,
            original_filename=doc.original_filename,
            file_size_bytes=doc.file_size_bytes,
            s3_key=doc.s3_key,
        )

    async def create(
        self, doc: Document, *, session: AsyncSession | None = None
    ) -> Document:
        async with self._session_scope(session) as s:
            model = self._to_model(doc)
            s.add(model)
            await s.flush()
            await s.refresh(model)
            return self._to_domain(model)

    async def get_by_id(
        self, id: uuid.UUID, *, session: AsyncSession | None = None
    ) -> Document | None:
        async with self._session_scope(session) as s:
            result = await s.get(DocumentModel, id)
            return self._to_domain(result) if result else None

    async def get_by_hash(
        self,
        content_hash: str,
        *,
        collection: str | None = None,
        session: AsyncSession | None = None,
    ) -> Document | None:
        async with self._session_scope(session) as s:
            stmt = select(DocumentModel).where(
                DocumentModel.content_hash == content_hash
            )
            if collection is not None:
                stmt = stmt.where(DocumentModel.collection == collection)
            result = await s.scalar(stmt)
            return self._to_domain(result) if result else None

    async def get_by_source(
        self, source: str, *, session: AsyncSession | None = None
    ) -> Document | None:
        async with self._session_scope(session) as s:
            stmt = select(DocumentModel).where(
                DocumentModel.source == source
            )
            result = await s.scalar(stmt)
            return self._to_domain(result) if result else None

    async def list(
        self,
        *,
        status: DocumentStatus | None = None,
        collection: str | None = None,
        limit: int = 50,
        offset: int = 0,
        session: AsyncSession | None = None,
    ) -> list[Document]:
        async with self._session_scope(session) as s:
            stmt = select(DocumentModel).order_by(
                DocumentModel.created_at.desc()
            )
            if status is not None:
                stmt = stmt.where(DocumentModel.status == status)
            if collection is not None:
                stmt = stmt.where(DocumentModel.collection == collection)
            stmt = stmt.limit(limit).offset(offset)
            results = await s.scalars(stmt)
            return [self._to_domain(r) for r in results]

    async def update_status(
        self,
        id: uuid.UUID,
        status: DocumentStatus,
        *,
        session: AsyncSession | None = None,
    ) -> None:
        async with self._session_scope(session) as s:
            stmt = (
                update(DocumentModel)
                .where(DocumentModel.id == id)
                .values(status=status)
            )
            await s.execute(stmt)

    async def delete(
        self, id: uuid.UUID, *, session: AsyncSession | None = None
    ) -> None:
        async with self._session_scope(session) as s:
            stmt = delete(DocumentModel).where(DocumentModel.id == id)
            await s.execute(stmt)

    async def get_ids_by_filters(
        self,
        *,
        source: str | None = None,
        file_type: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        collection: str | None = None,
        session: AsyncSession | None = None,
    ) -> list[uuid.UUID]:  # type: ignore[valid-type]
        """Return document IDs matching the given filters."""
        async with self._session_scope(session) as s:
            stmt = select(DocumentModel.id)
            if source is not None:
                stmt = stmt.where(DocumentModel.source == source)
            if file_type is not None:
                stmt = stmt.where(DocumentModel.file_type == file_type)
            if date_from is not None:
                stmt = stmt.where(DocumentModel.created_at >= date_from)
            if date_to is not None:
                stmt = stmt.where(DocumentModel.created_at <= date_to)
            if collection is not None:
                stmt = stmt.where(DocumentModel.collection == collection)
            results = await s.scalars(stmt)
            return list(results)

    async def count(
        self,
        *,
        status: DocumentStatus | None = None,
        collection: str | None = None,
        session: AsyncSession | None = None,
    ) -> int:
        async with self._session_scope(session) as s:
            stmt = select(func.count()).select_from(DocumentModel)
            if status is not None:
                stmt = stmt.where(DocumentModel.status == status)
            if collection is not None:
                stmt = stmt.where(DocumentModel.collection == collection)
            result = await s.scalar(stmt)
            return result or 0

    async def update_s3_key(
        self,
        id: uuid.UUID,
        s3_key: str,
        *,
        session: AsyncSession | None = None,
    ) -> None:
        async with self._session_scope(session) as s:
            stmt = (
                update(DocumentModel)
                .where(DocumentModel.id == id)
                .values(s3_key=s3_key)
            )
            await s.execute(stmt)

    async def get_collections_by_ids(
        self,
        ids: list[uuid.UUID],
        *,
        session: AsyncSession | None = None,
    ) -> dict[uuid.UUID, str]:
        """Return {document_id: collection} for a batch of document IDs."""
        if not ids:
            return {}
        async with self._session_scope(session) as s:
            stmt = select(
                DocumentModel.id, DocumentModel.collection
            ).where(DocumentModel.id.in_(ids))
            rows = await s.execute(stmt)
            return {row.id: row.collection for row in rows}
