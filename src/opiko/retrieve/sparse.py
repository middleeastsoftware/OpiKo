"""PostgreSQL full-text sparse search for hybrid retrieval."""

from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


class PgSparseSearcher:
    """Execute full-text search against PG ``chunks`` table using ``ts_rank_cd``."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def search(
        self,
        query: str,
        top_k: int = 10,
        collection: str | None = None,
    ) -> list[tuple[uuid.UUID, float]]:
        """Return ``(chunk_id, rank)`` pairs ordered by full-text relevance.

        Uses PostgreSQL ``plainto_tsquery`` for robustness (no syntax errors
        from user input) and ``ts_rank_cd`` for cover-density ranking.
        """
        if collection is not None:
            sql = text("""
                SELECT c.id,
                       ts_rank_cd(to_tsvector('english', c.content),
                                  plainto_tsquery('english', :query)) AS rank
                FROM chunks c
                JOIN documents d ON c.document_id = d.id
                WHERE to_tsvector('english', c.content)
                      @@ plainto_tsquery('english', :query)
                  AND d.collection = :collection
                ORDER BY rank DESC
                LIMIT :top_k
            """)
            params = {"query": query, "collection": collection, "top_k": top_k}
        else:
            sql = text("""
                SELECT c.id,
                       ts_rank_cd(to_tsvector('english', c.content),
                                  plainto_tsquery('english', :query)) AS rank
                FROM chunks c
                WHERE to_tsvector('english', c.content)
                      @@ plainto_tsquery('english', :query)
                ORDER BY rank DESC
                LIMIT :top_k
            """)
            params = {"query": query, "top_k": top_k}
        async with self._session_factory() as session:
            result = await session.execute(sql, params)
            return [(row.id, float(row.rank)) for row in result.all()]
