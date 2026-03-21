"""Manages lifecycle of all storage connections."""

from __future__ import annotations

from typing import TYPE_CHECKING
from types import TracebackType

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from qdrant_client import AsyncQdrantClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from opiko.ingest.db.mongo_client import (
    create_mongo_client,
    ensure_mongo_indexes,
    get_mongo_database,
)
from opiko.ingest.db.pg_session import create_engine, create_session_factory
from opiko.shared.config import OpiKoSettings

if TYPE_CHECKING:
    from opiko.ingest.repositories.object_store import BaseObjectStore


class ConnectionManager:
    """Manages lifecycle of all storage connections."""

    def __init__(self, settings: OpiKoSettings) -> None:
        from opiko.ingest.repositories.object_store import BaseObjectStore

        self._settings = settings
        self._pg_engine: AsyncEngine | None = None
        self._pg_session_factory: async_sessionmaker[AsyncSession] | None = None
        self._mongo_client: AsyncIOMotorClient | None = None  # type: ignore[type-arg]
        self._mongo_db: AsyncIOMotorDatabase | None = None  # type: ignore[type-arg]
        self._qdrant_client: AsyncQdrantClient | None = None
        self._object_store: BaseObjectStore | None = None

    async def initialize(self) -> None:
        """Initialize all storage connections."""
        # PostgreSQL
        self._pg_engine = create_engine(self._settings)
        self._pg_session_factory = create_session_factory(self._pg_engine)

        # MongoDB
        self._mongo_client = create_mongo_client(self._settings)
        self._mongo_db = get_mongo_database(self._mongo_client, self._settings)

        await ensure_mongo_indexes(self._mongo_db)

        # Qdrant
        self._qdrant_client = AsyncQdrantClient(
            host=self._settings.qdrant_host,
            port=self._settings.qdrant_port,
        )

        # Object Store (S3-compatible) — opt-in
        if self._settings.object_store_enabled:
            from opiko.ingest.repositories.object_store import S3ObjectStore

            self._object_store = S3ObjectStore(
                endpoint=self._settings.object_store_endpoint,
                access_key=self._settings.object_store_access_key,
                secret_key=self._settings.object_store_secret_key,
                bucket=self._settings.object_store_bucket,
                region=self._settings.object_store_region,
            )

    async def close(self) -> None:
        """Dispose all connections."""
        if self._pg_engine is not None:
            await self._pg_engine.dispose()
            self._pg_engine = None

        if self._mongo_client is not None:
            self._mongo_client.close()
            self._mongo_client = None

        if self._qdrant_client is not None:
            await self._qdrant_client.close()
            self._qdrant_client = None

    async def __aenter__(self) -> ConnectionManager:
        await self.initialize()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        await self.close()

    @property
    def pg_session_factory(self) -> async_sessionmaker[AsyncSession]:
        assert self._pg_session_factory is not None, "Not initialized"
        return self._pg_session_factory

    @property
    def mongo_db(self) -> AsyncIOMotorDatabase:  # type: ignore[type-arg]
        assert self._mongo_db is not None, "Not initialized"
        return self._mongo_db

    @property
    def qdrant_client(self) -> AsyncQdrantClient:
        assert self._qdrant_client is not None, "Not initialized"
        return self._qdrant_client

    @property
    def object_store(self) -> BaseObjectStore | None:
        """Return the object store if enabled, else None."""
        return self._object_store
