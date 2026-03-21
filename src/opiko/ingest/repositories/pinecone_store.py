"""Pinecone vector store implementation."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from opiko.ingest.models import EmbeddedChunk
from opiko.ingest.repositories.vector_store import BaseVectorStore
from opiko.shared.exceptions import StoreError


class PineconeVectorStore(BaseVectorStore):
    """Pinecone implementation of vector storage.

    Pinecone uses *indexes* rather than collections.  The synchronous
    ``pinecone`` Python client is wrapped with ``asyncio.to_thread``
    so every public method remains async-compatible.
    """

    _UPSERT_BATCH_SIZE = 100

    def __init__(self, api_key: str, environment: str = "us-east-1") -> None:
        from pinecone import Pinecone

        self._client = Pinecone(api_key=api_key)
        self._environment = environment

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _get_index(self, name: str):  # noqa: ANN202
        """Return a Pinecone ``Index`` handle (synchronous)."""
        return self._client.Index(name)

    # ------------------------------------------------------------------
    # BaseVectorStore interface
    # ------------------------------------------------------------------

    async def create_collection(self, name: str, dimension: int) -> None:
        try:
            from pinecone import ServerlessSpec

            existing = await asyncio.to_thread(self._client.list_indexes)
            if name not in [idx.name for idx in existing]:
                await asyncio.to_thread(
                    self._client.create_index,
                    name=name,
                    dimension=dimension,
                    metric="cosine",
                    spec=ServerlessSpec(
                        cloud="aws", region=self._environment
                    ),
                )
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(
                f"Pinecone create_collection failed: {exc}"
            ) from exc

    async def collection_exists(self, name: str) -> bool:
        try:
            existing = await asyncio.to_thread(self._client.list_indexes)
            return name in [idx.name for idx in existing]
        except Exception as exc:
            raise StoreError(
                f"Pinecone collection_exists failed: {exc}"
            ) from exc

    async def upsert(
        self, chunks: list[EmbeddedChunk], collection_name: str
    ) -> None:
        try:
            index = self._get_index(collection_name)
            vectors = [
                {
                    "id": str(c.id),
                    "values": c.embedding,
                    "metadata": {
                        "chunk_id": str(c.id),
                        "document_id": str(c.document_id),
                        "chunk_index": c.chunk_index,
                        "content_hash": c.content_hash,
                        "embedding_model": c.embedding_model,
                        "collection": c.collection,
                    },
                }
                for c in chunks
            ]
            for i in range(0, len(vectors), self._UPSERT_BATCH_SIZE):
                batch = vectors[i : i + self._UPSERT_BATCH_SIZE]
                await asyncio.to_thread(index.upsert, vectors=batch)
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(f"Pinecone upsert failed: {exc}") from exc

    async def search(
        self,
        vector: list[float],
        collection_name: str,
        top_k: int = 10,
        filters: dict[str, Any] | None = None,
        score_threshold: float | None = None,
    ) -> list[dict[str, Any]]:
        try:
            index = self._get_index(collection_name)

            pinecone_filter: dict[str, Any] | None = None
            if filters:
                pinecone_filter = {}
                if "document_ids" in filters:
                    pinecone_filter["document_id"] = {
                        "$in": filters["document_ids"]
                    }
                if "collection" in filters:
                    pinecone_filter["collection"] = filters["collection"]

            results = await asyncio.to_thread(
                index.query,
                vector=vector,
                top_k=top_k,
                include_metadata=True,
                filter=pinecone_filter or None,
            )

            hits: list[dict[str, Any]] = []
            for match in results.matches:
                if score_threshold is not None and match.score < score_threshold:
                    continue
                hits.append(
                    {
                        "chunk_id": match.metadata.get("chunk_id"),
                        "document_id": match.metadata.get("document_id"),
                        "score": match.score,
                        "payload": match.metadata,
                    }
                )
            return hits
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(f"Pinecone search failed: {exc}") from exc

    async def delete_by_ids(
        self, ids: list[uuid.UUID], collection_name: str
    ) -> None:
        try:
            index = self._get_index(collection_name)
            str_ids = [str(id_) for id_ in ids]
            await asyncio.to_thread(index.delete, ids=str_ids)
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(
                f"Pinecone delete_by_ids failed: {exc}"
            ) from exc

    async def delete_collection(self, name: str) -> None:
        try:
            await asyncio.to_thread(self._client.delete_index, name)
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(
                f"Pinecone delete_collection failed: {exc}"
            ) from exc
