"""Motor (async pymongo) client factory."""

from __future__ import annotations

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from opiko.shared.config import OpiKoSettings


def create_mongo_client(settings: OpiKoSettings) -> AsyncIOMotorClient:  # type: ignore[type-arg]
    """Create an async Motor client from settings."""
    return AsyncIOMotorClient(settings.mongo_dsn)


def get_mongo_database(
    client: AsyncIOMotorClient,  # type: ignore[type-arg]
    settings: OpiKoSettings,
) -> AsyncIOMotorDatabase:  # type: ignore[type-arg]
    """Get the configured MongoDB database."""
    return client[settings.mongo_database]


async def ensure_mongo_indexes(db: AsyncIOMotorDatabase) -> None:  # type: ignore[type-arg]
    """Create indexes for all MongoDB collections (idempotent)."""
    from opiko.ingest.repositories.mongo_enrichment import MongoEnrichmentRepo
    from opiko.ingest.repositories.mongo_metadata import MongoMetadataRepo
    from opiko.pipeline.repositories.mongo_trace import MongoTraceRepo

    await MongoMetadataRepo(db).ensure_indexes()
    await MongoEnrichmentRepo(db).ensure_indexes()
    await MongoTraceRepo(db).ensure_indexes()


__all__ = ["create_mongo_client", "ensure_mongo_indexes", "get_mongo_database"]
