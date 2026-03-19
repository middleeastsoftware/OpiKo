"""Vector store repository with Qdrant implementation."""

from __future__ import annotations

import abc
import uuid
from typing import Any

from qdrant_client import AsyncQdrantClient, models

from opiko.ingest.models import EmbeddedChunk
from opiko.shared.exceptions import StoreError


class BaseVectorStore(abc.ABC):
    """Abstract interface for vector storage."""

    @abc.abstractmethod
    async def upsert(
        self, chunks: list[EmbeddedChunk], collection_name: str
    ) -> None:
        """Insert or update embedded chunks in the vector store.

        Args:
            chunks: List of embedded chunks to store.
            collection_name: Target collection name.

        Raises:
            StoreError: If the upsert operation fails.
        """
        ...

    @abc.abstractmethod
    async def delete_by_ids(
        self, ids: list[uuid.UUID], collection_name: str
    ) -> None:
        """Delete vectors by their IDs from a collection.

        Args:
            ids: List of chunk UUIDs to delete.
            collection_name: Collection to delete from.

        Raises:
            StoreError: If the delete operation fails.
        """
        ...

    @abc.abstractmethod
    async def delete_collection(self, name: str) -> None:
        """Delete an entire collection from the vector store.

        Args:
            name: Name of the collection to delete.

        Raises:
            StoreError: If the collection cannot be deleted.
        """
        ...

    @abc.abstractmethod
    async def create_collection(self, name: str, dimension: int) -> None:
        """Create a new collection with the given vector dimension.

        Args:
            name: Name for the new collection.
            dimension: Dimensionality of the vectors to store.

        Raises:
            StoreError: If the collection cannot be created.
        """
        ...

    @abc.abstractmethod
    async def collection_exists(self, name: str) -> bool:
        """Check whether a collection exists in the vector store.

        Args:
            name: Name of the collection to check.

        Returns:
            True if the collection exists.
        """
        ...

    @abc.abstractmethod
    async def search(
        self,
        vector: list[float],
        collection_name: str,
        top_k: int = 10,
        filters: dict[str, Any] | None = None,
        score_threshold: float | None = None,
    ) -> list[dict[str, Any]]:
        """Search for similar vectors in a collection.

        Args:
            vector: Query embedding vector.
            collection_name: Collection to search in.
            top_k: Maximum number of results to return.
            filters: Optional metadata filters to narrow results.
            score_threshold: Minimum similarity score to include.

        Returns:
            List of result dicts with chunk_id, document_id, score, and payload.

        Raises:
            StoreError: If the search operation fails.
        """
        ...


class QdrantVectorStore(BaseVectorStore):
    """Qdrant implementation of vector storage."""

    def __init__(self, client: AsyncQdrantClient) -> None:
        self._client = client

    async def create_collection(self, name: str, dimension: int) -> None:
        await self._client.create_collection(
            collection_name=name,
            vectors_config=models.VectorParams(
                size=dimension,
                distance=models.Distance.COSINE,
            ),
        )

    async def collection_exists(self, name: str) -> bool:
        return await self._client.collection_exists(name)

    async def upsert(
        self, chunks: list[EmbeddedChunk], collection_name: str
    ) -> None:
        try:
            points = [
                models.PointStruct(
                    id=str(chunk.id),
                    vector=chunk.embedding,
                    payload={
                        "chunk_id": str(chunk.id),
                        "document_id": str(chunk.document_id),
                        "chunk_index": chunk.chunk_index,
                        "content_hash": chunk.content_hash,
                        "embedding_model": chunk.embedding_model,
                        "collection": chunk.collection,
                    },
                )
                for chunk in chunks
            ]
            await self._client.upsert(
                collection_name=collection_name, points=points
            )
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(f"Vector upsert failed: {exc}") from exc

    async def search(
        self,
        vector: list[float],
        collection_name: str,
        top_k: int = 10,
        filters: dict[str, Any] | None = None,
        score_threshold: float | None = None,
    ) -> list[dict[str, Any]]:
        try:
            must_conditions: list[models.FieldCondition] = []
            if filters and "document_ids" in filters:
                must_conditions.append(
                    models.FieldCondition(
                        key="document_id",
                        match=models.MatchAny(
                            any=filters["document_ids"],
                        ),
                    )
                )
            if filters and "collection" in filters:
                must_conditions.append(
                    models.FieldCondition(
                        key="collection",
                        match=models.MatchValue(
                            value=filters["collection"],
                        ),
                    )
                )
            query_filter = (
                models.Filter(must=must_conditions)
                if must_conditions
                else None
            )

            results = await self._client.query_points(
                collection_name=collection_name,
                query=vector,
                limit=top_k,
                query_filter=query_filter,
                score_threshold=score_threshold,
            )
            return [
                {
                    "chunk_id": hit.payload.get("chunk_id") if hit.payload else None,
                    "document_id": (
                        hit.payload.get("document_id")
                        if hit.payload
                        else None
                    ),
                    "score": hit.score,
                    "payload": hit.payload or {},
                }
                for hit in results.points
            ]
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(f"Vector search failed: {exc}") from exc

    async def delete_by_ids(
        self, ids: list[uuid.UUID], collection_name: str
    ) -> None:
        await self._client.delete(
            collection_name=collection_name,
            points_selector=models.PointIdsList(
                points=[str(id) for id in ids],
            ),
        )

    async def delete_collection(self, name: str) -> None:
        await self._client.delete_collection(name)
