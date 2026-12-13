"""Health checking for all storage backends."""

from __future__ import annotations

import time

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from opiko.ingest.db.connections import ConnectionManager


class StoreHealth(BaseModel):
    """Health status of a single store."""

    model_config = ConfigDict(frozen=True)

    name: str
    healthy: bool
    latency_ms: float
    error: str | None = None


class HealthReport(BaseModel):
    """Aggregated health status across all stores."""

    model_config = ConfigDict(frozen=True)

    stores: list[StoreHealth]

    @property
    def overall_healthy(self) -> bool:
        return all(s.healthy for s in self.stores)


class HealthChecker:
    """Checks connectivity to PG, Mongo, and Qdrant."""

    def __init__(self, conn: ConnectionManager) -> None:
        self._conn = conn

    async def check_all(self) -> HealthReport:
        results = [
            await self.check_pg(),
            await self.check_mongo(),
            await self.check_qdrant(),
        ]
        obj_health = await self.check_object_store()
        if obj_health is not None:
            results.append(obj_health)
        neo4j_health = await self.check_neo4j()
        if neo4j_health is not None:
            results.append(neo4j_health)
        return HealthReport(stores=results)

    async def check_pg(self) -> StoreHealth:
        start = time.perf_counter()
        try:
            async with self._conn.pg_session_factory() as session:
                await session.execute(text("SELECT 1"))
            elapsed = (time.perf_counter() - start) * 1000
            return StoreHealth(name="postgresql", healthy=True, latency_ms=elapsed)
        except Exception as exc:
            elapsed = (time.perf_counter() - start) * 1000
            return StoreHealth(
                name="postgresql",
                healthy=False,
                latency_ms=elapsed,
                error=str(exc),
            )

    async def check_mongo(self) -> StoreHealth:
        start = time.perf_counter()
        try:
            await self._conn.mongo_db.command("ping")
            elapsed = (time.perf_counter() - start) * 1000
            return StoreHealth(name="mongodb", healthy=True, latency_ms=elapsed)
        except Exception as exc:
            elapsed = (time.perf_counter() - start) * 1000
            return StoreHealth(
                name="mongodb",
                healthy=False,
                latency_ms=elapsed,
                error=str(exc),
            )

    async def check_qdrant(self) -> StoreHealth:
        start = time.perf_counter()
        try:
            await self._conn.qdrant_client.get_collections()
            elapsed = (time.perf_counter() - start) * 1000
            return StoreHealth(name="qdrant", healthy=True, latency_ms=elapsed)
        except Exception as exc:
            elapsed = (time.perf_counter() - start) * 1000
            return StoreHealth(
                name="qdrant",
                healthy=False,
                latency_ms=elapsed,
                error=str(exc),
            )

    async def check_object_store(self) -> StoreHealth | None:
        """Check object store health. Returns None when disabled."""
        if self._conn.object_store is None:
            return None
        start = time.perf_counter()
        try:
            await self._conn.object_store.health_check()
            elapsed = (time.perf_counter() - start) * 1000
            return StoreHealth(
                name="object_store",
                healthy=True,
                latency_ms=elapsed,
            )
        except Exception as exc:
            elapsed = (time.perf_counter() - start) * 1000
            return StoreHealth(
                name="object_store",
                healthy=False,
                latency_ms=elapsed,
                error=str(exc),
            )

    async def check_neo4j(self) -> StoreHealth | None:
        """Check Neo4j health. Returns None when disabled or driver unavailable."""
        driver = self._conn.neo4j_driver
        if driver is None:
            return None
        start = time.perf_counter()
        try:
            async with driver.session() as session:
                result = await session.run("RETURN 1 AS ok")
                await result.single()
            elapsed = (time.perf_counter() - start) * 1000
            return StoreHealth(name="neo4j", healthy=True, latency_ms=elapsed)
        except Exception as exc:
            elapsed = (time.perf_counter() - start) * 1000
            return StoreHealth(
                name="neo4j",
                healthy=False,
                latency_ms=elapsed,
                error=str(exc),
            )
