"""Weaviate vector store implementation (v4 client)."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from opiko.ingest.models import EmbeddedChunk
from opiko.ingest.repositories.vector_store import BaseVectorStore
from opiko.shared.exceptions import StoreError


def _collection_class_name(name: str) -> str:
    """Weaviate class names must start with an uppercase letter."""
    return name[0].upper() + name[1:] if name else name


class WeaviateVectorStore(BaseVectorStore):
    """Weaviate v4 implementation of vector storage.

    The ``weaviate-client`` v4 API is synchronous, so all calls are
    wrapped with ``asyncio.to_thread``.
    """

    def __init__(
        self,
        url: str = "http://localhost:8080",
        api_key: str | None = None,
    ) -> None:
        import weaviate

        auth = (
            weaviate.auth.AuthApiKey(api_key) if api_key else None
        )
        self._client = weaviate.connect_to_custom(
            http_host=url.replace("http://", "").replace("https://", "").split(":")[0],
            http_port=int(url.rsplit(":", 1)[-1]) if ":" in url.rsplit("/", 1)[-1] else 8080,
            http_secure=url.startswith("https"),
            grpc_host=url.replace("http://", "").replace("https://", "").split(":")[0],
            grpc_port=50051,
            grpc_secure=url.startswith("https"),
            auth_credentials=auth,
        )

    # ------------------------------------------------------------------
    # BaseVectorStore interface
    # ------------------------------------------------------------------

    async def create_collection(self, name: str, dimension: int) -> None:
        try:
            import weaviate.classes.config as wvc

            class_name = _collection_class_name(name)

            def _create() -> None:
                if not self._client.collections.exists(class_name):
                    self._client.collections.create(
                        name=class_name,
                        vectorizer_config=wvc.Configure.Vectorizer.none(),
                        properties=[
                            wvc.Property(
                                name="chunk_id",
                                data_type=wvc.DataType.TEXT,
                            ),
                            wvc.Property(
                                name="document_id",
                                data_type=wvc.DataType.TEXT,
                            ),
                            wvc.Property(
                                name="chunk_index",
                                data_type=wvc.DataType.INT,
                            ),
                            wvc.Property(
                                name="content_hash",
                                data_type=wvc.DataType.TEXT,
                            ),
                            wvc.Property(
                                name="embedding_model",
                                data_type=wvc.DataType.TEXT,
                            ),
                            wvc.Property(
                                name="collection_name",
                                data_type=wvc.DataType.TEXT,
                            ),
                        ],
                    )

            await asyncio.to_thread(_create)
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(
                f"Weaviate create_collection failed: {exc}"
            ) from exc

    async def collection_exists(self, name: str) -> bool:
        try:
            class_name = _collection_class_name(name)
            return await asyncio.to_thread(
                self._client.collections.exists, class_name
            )
        except Exception as exc:
            raise StoreError(
                f"Weaviate collection_exists failed: {exc}"
            ) from exc

    async def upsert(
        self, chunks: list[EmbeddedChunk], collection_name: str
    ) -> None:
        try:
            class_name = _collection_class_name(collection_name)

            def _upsert() -> None:
                collection = self._client.collections.get(class_name)
                with collection.batch.dynamic() as batch:
                    for chunk in chunks:
                        batch.add_object(
                            uuid=str(chunk.id),
                            vector=chunk.embedding,
                            properties={
                                "chunk_id": str(chunk.id),
                                "document_id": str(chunk.document_id),
                                "chunk_index": chunk.chunk_index,
                                "content_hash": chunk.content_hash,
                                "embedding_model": chunk.embedding_model,
                                "collection_name": chunk.collection,
                            },
                        )

            await asyncio.to_thread(_upsert)
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(f"Weaviate upsert failed: {exc}") from exc

    async def search(
        self,
        vector: list[float],
        collection_name: str,
        top_k: int = 10,
        filters: dict[str, Any] | None = None,
        score_threshold: float | None = None,
    ) -> list[dict[str, Any]]:
        try:
            import weaviate.classes.query as wvq

            class_name = _collection_class_name(collection_name)

            def _search() -> list[dict[str, Any]]:
                collection = self._client.collections.get(class_name)

                wv_filters = None
                if filters:
                    conditions = []
                    if "document_ids" in filters:
                        conditions.append(
                            wvq.Filter.by_property("document_id").contains_any(
                                filters["document_ids"]
                            )
                        )
                    if "collection" in filters:
                        conditions.append(
                            wvq.Filter.by_property("collection_name").equal(
                                filters["collection"]
                            )
                        )
                    if conditions:
                        wv_filters = conditions[0]
                        for cond in conditions[1:]:
                            wv_filters = wv_filters & cond

                response = collection.query.near_vector(
                    near_vector=vector,
                    limit=top_k,
                    filters=wv_filters,
                    return_metadata=wvq.MetadataQuery(distance=True),
                )

                hits: list[dict[str, Any]] = []
                for obj in response.objects:
                    # Weaviate returns distance; convert to similarity score
                    distance = obj.metadata.distance if obj.metadata.distance is not None else 0.0
                    score = 1.0 - distance
                    if score_threshold is not None and score < score_threshold:
                        continue
                    props = obj.properties
                    hits.append(
                        {
                            "chunk_id": props.get("chunk_id"),
                            "document_id": props.get("document_id"),
                            "score": score,
                            "payload": props,
                        }
                    )
                return hits

            return await asyncio.to_thread(_search)
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(f"Weaviate search failed: {exc}") from exc

    async def delete_by_ids(
        self, ids: list[uuid.UUID], collection_name: str
    ) -> None:
        try:
            class_name = _collection_class_name(collection_name)

            def _delete() -> None:
                collection = self._client.collections.get(class_name)
                for id_ in ids:
                    collection.data.delete_by_id(str(id_))

            await asyncio.to_thread(_delete)
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(
                f"Weaviate delete_by_ids failed: {exc}"
            ) from exc

    async def delete_collection(self, name: str) -> None:
        try:
            class_name = _collection_class_name(name)
            await asyncio.to_thread(
                self._client.collections.delete, class_name
            )
        except StoreError:
            raise
        except Exception as exc:
            raise StoreError(
                f"Weaviate delete_collection failed: {exc}"
            ) from exc
