"""pgvector (PostgreSQL + vector extension) vector store implementation."""

from __future__ import annotations

import uuid
from typing import Any

from opiko.ingest.models import EmbeddedChunk
from opiko.ingest.repositories.vector_store import BaseVectorStore
from opiko.shared.exceptions import StoreError


class PgVectorStore(BaseVectorStore):
    """pgvector implementation of vector storage.

    Uses ``asyncpg`` (already in project dependencies) with the
    ``pgvector`` PostgreSQL extension.  Each logical collection is
    mapped to its own table.
    """

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._pool: Any | None = None

    async def _get_pool(self):  # noqa: ANN202
        """Lazily initialise and return the asyncpg connection pool."""
        if self._pool is None:
            import asyncpg

            self._pool = await asyncpg.create_pool(self._dsn)
            # Register vector type codec for pgvector
            async with self._pool.acquire() as conn:
                await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        return self._pool

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _table_name(collection_name: str) -> str:
        """Sanitise a collection name for use as a PG table name."""
        # Only allow alphanumerics and underscores to prevent SQL injection
        sanitised = "".join(
            c if c.isalnum() or c == "_" else "_" for c in collection_name
        )
        return f"vec_{sanitised}"

    # ------------------------------------------------------------------
    # BaseVectorStore interface
    # ------------------------------------------------------------------

    async def create_collection(self, name: str, dimension: int) -> None:
        try:
            pool = await self._get_pool()
            table = self._table_name(name)
            async with pool.acquire() as conn:
                await conn.execute(f"""
                    CREATE TABLE IF NOT EXISTS {table} (
                        id UUID PRIMARY KEY,
                        embedding vector({dimension}),
                        chunk_id UUID,
                        document_id UUID,
                        chunk_index INTEGER,
                        content_hash TEXT,
                        embedding_model TEXT,
                        collection TEXT,
                        metadata JSONB DEFAULT '{{}}'
                    )
                """)
                # Create an HNSW index for fast approximate nearest-neighbour search
                await conn.execute(f"""
                    CREATE INDEX IF NOT EXISTS idx_{table}_embedding
                    ON {table}
                    USING hnsw (embedding vector_cosine_ops)
                """)
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(
                f"pgvector create_collection failed: {exc}"
            ) from exc

    async def collection_exists(self, name: str) -> bool:
        try:
            pool = await self._get_pool()
            table = self._table_name(name)
            async with pool.acquire() as conn:
                row = await conn.fetchval(
                    """
                    SELECT EXISTS (
                        SELECT 1 FROM information_schema.tables
                        WHERE table_name = $1
                    )
                    """,
                    table,
                )
                return bool(row)
        except Exception as exc:
            raise StoreError(
                f"pgvector collection_exists failed: {exc}"
            ) from exc

    async def upsert(
        self, chunks: list[EmbeddedChunk], collection_name: str
    ) -> None:
        try:
            pool = await self._get_pool()
            table = self._table_name(collection_name)
            async with pool.acquire() as conn:
                for chunk in chunks:
                    await conn.execute(
                        f"""
                        INSERT INTO {table}
                            (id, embedding, chunk_id, document_id,
                             chunk_index, content_hash, embedding_model, collection)
                        VALUES ($1, $2::vector, $3, $4, $5, $6, $7, $8)
                        ON CONFLICT (id) DO UPDATE SET
                            embedding = EXCLUDED.embedding,
                            chunk_index = EXCLUDED.chunk_index,
                            content_hash = EXCLUDED.content_hash,
                            embedding_model = EXCLUDED.embedding_model,
                            collection = EXCLUDED.collection
                        """,
                        chunk.id,
                        str(chunk.embedding),
                        chunk.id,
                        chunk.document_id,
                        chunk.chunk_index,
                        chunk.content_hash,
                        chunk.embedding_model,
                        chunk.collection,
                    )
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(f"pgvector upsert failed: {exc}") from exc

    async def search(
        self,
        vector: list[float],
        collection_name: str,
        top_k: int = 10,
        filters: dict[str, Any] | None = None,
        score_threshold: float | None = None,
    ) -> list[dict[str, Any]]:
        try:
            pool = await self._get_pool()
            table = self._table_name(collection_name)

            # Build optional WHERE clauses
            conditions: list[str] = []
            params: list[Any] = [str(vector), top_k]
            param_idx = 3  # $1 = vector, $2 = top_k

            if filters:
                if "document_ids" in filters:
                    placeholders = ", ".join(
                        f"${param_idx + i}"
                        for i in range(len(filters["document_ids"]))
                    )
                    conditions.append(
                        f"document_id::text IN ({placeholders})"
                    )
                    params.extend(filters["document_ids"])
                    param_idx += len(filters["document_ids"])
                if "collection" in filters:
                    conditions.append(f"collection = ${param_idx}")
                    params.append(filters["collection"])
                    param_idx += 1

            where_clause = (
                "WHERE " + " AND ".join(conditions) if conditions else ""
            )

            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    f"""
                    SELECT id, chunk_id::text, document_id::text,
                           chunk_index, content_hash, embedding_model, collection,
                           1 - (embedding <=> $1::vector) AS score
                    FROM {table}
                    {where_clause}
                    ORDER BY embedding <=> $1::vector
                    LIMIT $2
                    """,
                    *params,
                )

            hits: list[dict[str, Any]] = []
            for row in rows:
                score = float(row["score"])
                if score_threshold is not None and score < score_threshold:
                    continue
                hits.append(
                    {
                        "chunk_id": row["chunk_id"],
                        "document_id": row["document_id"],
                        "score": score,
                        "payload": {
                            "chunk_id": row["chunk_id"],
                            "document_id": row["document_id"],
                            "chunk_index": row["chunk_index"],
                            "content_hash": row["content_hash"],
                            "embedding_model": row["embedding_model"],
                            "collection": row["collection"],
                        },
                    }
                )
            return hits
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(f"pgvector search failed: {exc}") from exc

    async def delete_by_ids(
        self, ids: list[uuid.UUID], collection_name: str
    ) -> None:
        try:
            pool = await self._get_pool()
            table = self._table_name(collection_name)
            async with pool.acquire() as conn:
                str_ids = [str(id_) for id_ in ids]
                await conn.execute(
                    f"DELETE FROM {table} WHERE id::text = ANY($1)",
                    str_ids,
                )
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(
                f"pgvector delete_by_ids failed: {exc}"
            ) from exc

    async def delete_collection(self, name: str) -> None:
        try:
            pool = await self._get_pool()
            table = self._table_name(name)
            async with pool.acquire() as conn:
                await conn.execute(f"DROP TABLE IF EXISTS {table}")
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(
                f"pgvector delete_collection failed: {exc}"
            ) from exc
