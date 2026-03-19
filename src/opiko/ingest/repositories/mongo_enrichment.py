"""MongoDB repository for chunk enrichments."""

from __future__ import annotations

import uuid
from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import UpdateOne


class MongoEnrichmentRepo:
    """CRUD operations for chunk enrichments in MongoDB."""

    COLLECTION = "chunk_enrichments"

    def __init__(self, db: AsyncIOMotorDatabase) -> None:  # type: ignore[type-arg]
        self._collection = db[self.COLLECTION]

    async def ensure_indexes(self) -> None:
        """Create indexes for common query patterns."""
        await self._collection.create_index("chunk_id", unique=True)
        await self._collection.create_index("document_id")

    async def upsert(self, chunk_id: uuid.UUID, enrichment: dict[str, Any]) -> None:
        enrichment["chunk_id"] = str(chunk_id)
        await self._collection.update_one(
            {"chunk_id": str(chunk_id)},
            {"$set": enrichment},
            upsert=True,
        )

    async def bulk_upsert(self, enrichments: list[dict[str, Any]]) -> None:
        if not enrichments:
            return
        operations = [
            UpdateOne(
                {"chunk_id": e["chunk_id"]},
                {"$set": e},
                upsert=True,
            )
            for e in enrichments
        ]
        await self._collection.bulk_write(operations)

    async def get_by_chunk(self, chunk_id: uuid.UUID) -> dict[str, Any] | None:
        result = await self._collection.find_one(
            {"chunk_id": str(chunk_id)},
            projection={"_id": False},
        )
        return result

    async def get_by_document(
        self, document_id: uuid.UUID, *, limit: int = 10_000
    ) -> list[dict[str, Any]]:
        cursor = self._collection.find(
            {"document_id": str(document_id)},
            projection={"_id": False},
        )
        return await cursor.to_list(length=limit)

    async def get_by_chunk_ids(
        self, chunk_ids: list[uuid.UUID]
    ) -> dict[str, dict[str, Any]]:
        """Batch fetch enrichments by chunk IDs.

        Returns dict keyed by chunk_id string.
        """
        if not chunk_ids:
            return {}
        cursor = self._collection.find(
            {"chunk_id": {"$in": [str(cid) for cid in chunk_ids]}},
            projection={"_id": False},
        )
        results = await cursor.to_list(length=len(chunk_ids) + 10)
        return {r["chunk_id"]: r for r in results}

    async def delete_by_document(self, document_id: uuid.UUID) -> int:
        result = await self._collection.delete_many({"document_id": str(document_id)})
        return result.deleted_count
