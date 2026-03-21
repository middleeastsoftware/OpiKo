"""ChromaDB vector store implementation."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from opiko.ingest.models import EmbeddedChunk
from opiko.ingest.repositories.vector_store import BaseVectorStore
from opiko.shared.exceptions import StoreError


class ChromaVectorStore(BaseVectorStore):
    """ChromaDB implementation of vector storage.

    Supports both local (persistent) and HTTP (client/server) modes.
    The ``chromadb`` Python client is synchronous, so all calls are
    wrapped with ``asyncio.to_thread``.
    """

    def __init__(
        self,
        url: str | None = None,
        persist_directory: str | None = None,
    ) -> None:
        import chromadb

        if url:
            # HTTP client mode
            host = url.replace("http://", "").replace("https://", "").split(":")[0]
            port_str = url.rsplit(":", 1)[-1].rstrip("/")
            port = int(port_str) if port_str.isdigit() else 8000
            self._client = chromadb.HttpClient(host=host, port=port)
        elif persist_directory:
            # Local persistent mode
            self._client = chromadb.PersistentClient(
                path=persist_directory
            )
        else:
            # In-memory (ephemeral) mode
            self._client = chromadb.EphemeralClient()

    # ------------------------------------------------------------------
    # BaseVectorStore interface
    # ------------------------------------------------------------------

    async def create_collection(self, name: str, dimension: int) -> None:
        try:
            await asyncio.to_thread(
                self._client.get_or_create_collection,
                name=name,
                metadata={"hnsw:space": "cosine", "dimension": dimension},
            )
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(
                f"Chroma create_collection failed: {exc}"
            ) from exc

    async def collection_exists(self, name: str) -> bool:
        try:

            def _exists() -> bool:
                existing = self._client.list_collections()
                return name in [c.name for c in existing]

            return await asyncio.to_thread(_exists)
        except Exception as exc:
            raise StoreError(
                f"Chroma collection_exists failed: {exc}"
            ) from exc

    async def upsert(
        self, chunks: list[EmbeddedChunk], collection_name: str
    ) -> None:
        try:

            def _upsert() -> None:
                collection = self._client.get_collection(collection_name)
                ids = [str(c.id) for c in chunks]
                embeddings = [c.embedding for c in chunks]
                metadatas = [
                    {
                        "chunk_id": str(c.id),
                        "document_id": str(c.document_id),
                        "chunk_index": c.chunk_index,
                        "content_hash": c.content_hash,
                        "embedding_model": c.embedding_model,
                        "collection": c.collection,
                    }
                    for c in chunks
                ]
                collection.upsert(
                    ids=ids, embeddings=embeddings, metadatas=metadatas
                )

            await asyncio.to_thread(_upsert)
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(f"Chroma upsert failed: {exc}") from exc

    async def search(
        self,
        vector: list[float],
        collection_name: str,
        top_k: int = 10,
        filters: dict[str, Any] | None = None,
        score_threshold: float | None = None,
    ) -> list[dict[str, Any]]:
        try:

            def _search() -> list[dict[str, Any]]:
                collection = self._client.get_collection(collection_name)

                where_filter: dict[str, Any] | None = None
                if filters:
                    conditions: list[dict[str, Any]] = []
                    if "document_ids" in filters:
                        conditions.append(
                            {
                                "document_id": {
                                    "$in": filters["document_ids"]
                                }
                            }
                        )
                    if "collection" in filters:
                        conditions.append(
                            {"collection": filters["collection"]}
                        )
                    if len(conditions) == 1:
                        where_filter = conditions[0]
                    elif len(conditions) > 1:
                        where_filter = {"$and": conditions}

                results = collection.query(
                    query_embeddings=[vector],
                    n_results=top_k,
                    where=where_filter,
                    include=["metadatas", "distances"],
                )

                hits: list[dict[str, Any]] = []
                if results["ids"] and results["ids"][0]:
                    distances = results["distances"][0] if results["distances"] else []
                    metadatas = results["metadatas"][0] if results["metadatas"] else []
                    for i, _id in enumerate(results["ids"][0]):
                        # Chroma returns cosine *distance*; convert to similarity
                        distance = distances[i] if i < len(distances) else 0.0
                        score = 1.0 - distance
                        if (
                            score_threshold is not None
                            and score < score_threshold
                        ):
                            continue
                        meta = metadatas[i] if i < len(metadatas) else {}
                        hits.append(
                            {
                                "chunk_id": meta.get("chunk_id"),
                                "document_id": meta.get("document_id"),
                                "score": score,
                                "payload": meta,
                            }
                        )
                return hits

            return await asyncio.to_thread(_search)
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(f"Chroma search failed: {exc}") from exc

    async def delete_by_ids(
        self, ids: list[uuid.UUID], collection_name: str
    ) -> None:
        try:

            def _delete() -> None:
                collection = self._client.get_collection(collection_name)
                collection.delete(ids=[str(id_) for id_ in ids])

            await asyncio.to_thread(_delete)
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(
                f"Chroma delete_by_ids failed: {exc}"
            ) from exc

    async def delete_collection(self, name: str) -> None:
        try:
            await asyncio.to_thread(self._client.delete_collection, name)
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(
                f"Chroma delete_collection failed: {exc}"
            ) from exc
