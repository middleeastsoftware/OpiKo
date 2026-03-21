"""Impact analysis for protected settings changes."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from opiko.ingest.db.pg_models import (
    ChunkModel,
    DocumentModel,
    DocumentStatus,
    EmbeddingStatus,
)
from opiko.ingest.db.pg_session import get_session

# Settings grouped by what they affect
_EMBEDDING_SETTINGS = frozenset({
    "embedding_provider",
    "embedding_model",
    "embedding_dimensions",
    "retrieve_embedding_provider",
    "retrieve_embedding_model",
})

_CHUNKING_SETTINGS = frozenset({
    "chunking_strategy",
    "chunk_size",
    "chunk_overlap",
})


class SettingsImpactAnalyzer:
    """Queries the database to assess impact of protected setting changes."""

    def __init__(
        self, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        self._factory = session_factory

    async def analyze(self, key: str, new_value: Any) -> dict[str, Any]:
        """Return an impact summary for changing *key* to *new_value*."""
        if key in _EMBEDDING_SETTINGS:
            return await self._embedding_impact(key, new_value)
        if key in _CHUNKING_SETTINGS:
            return await self._chunking_impact(key, new_value)
        return {
            "affected_documents": 0,
            "affected_chunks": 0,
            "description": f"No impact analysis available for {key!r}.",
            "requires_reprocessing": False,
        }

    async def _embedding_impact(
        self, key: str, new_value: Any
    ) -> dict[str, Any]:
        """Count documents/chunks that would need re-embedding."""
        async with get_session(self._factory) as session:
            doc_count = await self._count_completed_docs(session)
            chunk_count = await self._count_embedded_chunks(session)

        return {
            "affected_documents": doc_count,
            "affected_chunks": chunk_count,
            "description": (
                f"Changing {key!r} to {new_value!r} will affect "
                f"{doc_count} completed document(s) and {chunk_count} "
                f"embedded chunk(s). Existing embeddings will become "
                f"incompatible and require re-embedding."
            ),
            "requires_reprocessing": chunk_count > 0,
        }

    async def _chunking_impact(
        self, key: str, new_value: Any
    ) -> dict[str, Any]:
        """Count documents/chunks that would need re-chunking."""
        async with get_session(self._factory) as session:
            doc_count = await self._count_completed_docs(session)
            chunk_count = await self._count_all_chunks(session)

        return {
            "affected_documents": doc_count,
            "affected_chunks": chunk_count,
            "description": (
                f"Changing {key!r} to {new_value!r} will affect "
                f"{doc_count} completed document(s) and {chunk_count} "
                f"chunk(s). New documents will use the updated chunking "
                f"strategy. Existing chunks will NOT be re-chunked "
                f"automatically."
            ),
            "requires_reprocessing": chunk_count > 0,
        }

    @staticmethod
    async def _count_completed_docs(session: AsyncSession) -> int:
        result = await session.execute(
            select(func.count()).select_from(DocumentModel).where(
                DocumentModel.status == DocumentStatus.completed
            )
        )
        return result.scalar_one()

    @staticmethod
    async def _count_embedded_chunks(session: AsyncSession) -> int:
        result = await session.execute(
            select(func.count()).select_from(ChunkModel).where(
                ChunkModel.embedding_status == EmbeddingStatus.completed
            )
        )
        return result.scalar_one()

    @staticmethod
    async def _count_all_chunks(session: AsyncSession) -> int:
        result = await session.execute(
            select(func.count()).select_from(ChunkModel)
        )
        return result.scalar_one()
