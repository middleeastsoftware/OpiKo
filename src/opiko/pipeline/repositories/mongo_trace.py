"""MongoDB repository for pipeline trace payloads.

The lightweight run header lives in PostgreSQL (:class:`PgPipelineRunRepo`);
the rich per-stage trace payloads live here, keyed by ``run_id``. Stages are
serialized with ``model_dump(mode="json")`` (UUIDs/enums become JSON-safe) and
reconstructed into the typed ``Stage`` union via a Pydantic ``TypeAdapter`` —
each stage's ``stage`` ``Literal`` discriminator makes the union unambiguous.
"""

from __future__ import annotations

import uuid

from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import TypeAdapter

from opiko.pipeline.models import Stage

_STAGES_ADAPTER: TypeAdapter[list[Stage]] = TypeAdapter(list[Stage])


class MongoTraceRepo:
    """CRUD operations for pipeline trace payloads in MongoDB."""

    COLLECTION = "pipeline_traces"

    def __init__(self, db: AsyncIOMotorDatabase) -> None:  # type: ignore[type-arg]
        self._collection = db[self.COLLECTION]

    async def ensure_indexes(self) -> None:
        """Create indexes for common query patterns."""
        await self._collection.create_index("run_id", unique=True)

    async def upsert(self, run_id: uuid.UUID, stages: list[Stage]) -> None:
        """Store the stage payloads for *run_id* (upsert, overwriting prior)."""
        document = {
            "run_id": str(run_id),
            "stages": [stage.model_dump(mode="json") for stage in stages],
        }
        await self._collection.update_one(
            {"run_id": str(run_id)},
            {"$set": document},
            upsert=True,
        )

    async def get(self, run_id: uuid.UUID) -> list[Stage]:
        """Reconstruct the typed stage models for *run_id* (``[]`` if absent)."""
        result = await self._collection.find_one(
            {"run_id": str(run_id)},
            projection={"_id": False},
        )
        if result is None:
            return []
        return _STAGES_ADAPTER.validate_python(result.get("stages", []))


__all__ = ["MongoTraceRepo"]
