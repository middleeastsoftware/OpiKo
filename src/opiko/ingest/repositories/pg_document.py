"""PostgreSQL repository for documents."""

from __future__ import annotations

import uuid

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
            profile=model.profile,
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
            profile=doc.profile,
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
        self, content_hash: str, *, session: AsyncSession | None = None
    ) -> Document | None:
        async with self._session_scope(session) as s:
            stmt = select(DocumentModel).where(
                DocumentModel.content_hash == content_hash
            )
            result = await s.scalar(stmt)
            return self._to_domain(result) if result else None

    async def list(
        self,
        *,
        status: DocumentStatus | None = None,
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

    async def count(
        self,
        *,
        status: DocumentStatus | None = None,
        session: AsyncSession | None = None,
    ) -> int:
        async with self._session_scope(session) as s:
            stmt = select(func.count()).select_from(DocumentModel)
            if status is not None:
                stmt = stmt.where(DocumentModel.status == status)
            result = await s.scalar(stmt)
            return result or 0
