"""Manages lifecycle of all storage connections."""

from __future__ import annotations

from types import TracebackType
from typing import TYPE_CHECKING

from loguru import logger
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from neo4j import AsyncDriver, AsyncGraphDatabase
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

        self._settings = settings
        self._pg_engine: AsyncEngine | None = None
        self._pg_session_factory: async_sessionmaker[AsyncSession] | None = None
        self._mongo_client: AsyncIOMotorClient | None = None  # type: ignore[type-arg]
        self._mongo_db: AsyncIOMotorDatabase | None = None  # type: ignore[type-arg]
        self._qdrant_client: AsyncQdrantClient | None = None
        self._object_store: BaseObjectStore | None = None
        self._neo4j_driver: AsyncDriver | None = None
        self._store_status: dict[str, bool] = {}

    @property
    def store_status(self) -> dict[str, bool]:
        """Return a copy of the store initialization status."""
        return dict(self._store_status)

    async def _init_pg(self) -> None:
        """Initialize PostgreSQL connection."""
        try:
            self._pg_engine = create_engine(self._settings)
            self._pg_session_factory = create_session_factory(self._pg_engine)
            self._store_status["postgresql"] = True
            logger.info("PostgreSQL initialized successfully")
        except Exception:
            self._store_status["postgresql"] = False
            logger.exception("Failed to initialize PostgreSQL")

    async def _init_mongo(self) -> None:
        """Initialize MongoDB connection."""
        try:
            self._mongo_client = create_mongo_client(self._settings)
            self._mongo_db = get_mongo_database(self._mongo_client, self._settings)
            await ensure_mongo_indexes(self._mongo_db)
            self._store_status["mongodb"] = True
            logger.info("MongoDB initialized successfully")
        except Exception:
            self._store_status["mongodb"] = False
            logger.exception("Failed to initialize MongoDB")

    async def _init_qdrant(self) -> None:
        """Initialize Qdrant connection."""
        try:
            self._qdrant_client = AsyncQdrantClient(
                host=self._settings.qdrant_host,
                port=self._settings.qdrant_port,
            )
            self._store_status["qdrant"] = True
            logger.info("Qdrant initialized successfully")
        except Exception:
            self._store_status["qdrant"] = False
            logger.exception("Failed to initialize Qdrant")

    async def _init_object_store(self) -> None:
        """Initialize S3-compatible object store (opt-in)."""
        if not self._settings.object_store_enabled:
            return
        try:
            from opiko.ingest.repositories.object_store import S3ObjectStore

            self._object_store = S3ObjectStore(
                endpoint=self._settings.object_store_endpoint,
                access_key=self._settings.object_store_access_key,
                secret_key=self._settings.object_store_secret_key,
                bucket=self._settings.object_store_bucket,
                region=self._settings.object_store_region,
            )
            self._store_status["object_store"] = True
            logger.info("Object store initialized successfully")
        except Exception:
            self._store_status["object_store"] = False
            logger.exception("Failed to initialize object store")

    async def _init_neo4j(self) -> None:
        """Initialize Neo4j async driver."""
        if not self._settings.neo4j_enabled:
            logger.info("Neo4j is disabled — skipping initialization")
            return
        try:
            self._neo4j_driver = AsyncGraphDatabase.driver(
                self._settings.neo4j_uri,
                auth=(self._settings.neo4j_user, self._settings.neo4j_password),
                max_connection_pool_size=self._settings.neo4j_max_connection_pool_size,
            )
            # verify_connectivity() is synchronous in neo4j 5.x
            self._neo4j_driver.verify_connectivity()
            self._store_status["neo4j"] = True
            logger.info("Neo4j initialized successfully")
        except Exception:
            self._store_status["neo4j"] = False
            logger.exception("Failed to initialize Neo4j")

    async def initialize(self) -> None:
        """Initialize all storage connections.

        Each store is initialized independently. Failures are logged but
        do not prevent other stores from initializing, allowing the app
        to start in degraded mode.
        """
        await self._init_pg()
        await self._init_mongo()
        await self._init_qdrant()
        await self._init_object_store()
        await self._init_neo4j()

        ready = [name for name, ok in self._store_status.items() if ok]
        failed = [name for name, ok in self._store_status.items() if not ok]
        logger.info(
            "Store initialization complete: {ready} ready, {failed} failed",
            ready=ready,
            failed=failed,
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

        if self._neo4j_driver is not None:
            await self._neo4j_driver.close()
            self._neo4j_driver = None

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

    @property
    def neo4j_driver(self) -> AsyncDriver | None:
        """Return the Neo4j async driver, or None when disabled or unavailable."""
        return self._neo4j_driver
