"""MongoDB repository for document metadata."""

from __future__ import annotations

import uuid
from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase


class MongoMetadataRepo:
    """CRUD operations for document metadata in MongoDB."""

    COLLECTION = "document_metadata"

    def __init__(self, db: AsyncIOMotorDatabase) -> None:  # type: ignore[type-arg]
        self._collection = db[self.COLLECTION]

    async def ensure_indexes(self) -> None:
        """Create indexes for common query patterns."""
        await self._collection.create_index("document_id", unique=True)
        await self._collection.create_index("custom_tags")

    async def upsert(self, document_id: uuid.UUID, metadata: dict[str, Any]) -> None:
        metadata["document_id"] = str(document_id)
        await self._collection.update_one(
            {"document_id": str(document_id)},
            {"$set": metadata},
            upsert=True,
        )

    async def get(self, document_id: uuid.UUID) -> dict[str, Any] | None:
        result = await self._collection.find_one(
            {"document_id": str(document_id)},
            projection={"_id": False},
        )
        return result

    async def delete(self, document_id: uuid.UUID) -> None:
        await self._collection.delete_one({"document_id": str(document_id)})

    async def search_by_tags(
        self, tags: list[str], *, limit: int = 10_000
    ) -> list[dict[str, Any]]:
        cursor = self._collection.find(
            {"custom_tags": {"$all": tags}},
            projection={"_id": False},
        )
        return await cursor.to_list(length=limit)

    async def search_by_metadata(
        self, query: dict[str, Any], *, limit: int = 10_000
    ) -> list[dict[str, Any]]:
        """Query metadata documents by arbitrary key-value pairs."""
        cursor = self._collection.find(
            query,
            projection={"_id": False, "document_id": True},
        )
        return await cursor.to_list(length=limit)
