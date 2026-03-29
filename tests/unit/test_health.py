"""Tests for HealthChecker."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from opiko.health import HealthChecker, HealthReport, StoreHealth


@pytest.fixture()
def mock_conn() -> MagicMock:
    conn = MagicMock()

    # PG: session factory returns async context manager with execute
    session = AsyncMock()
    session.execute = AsyncMock()
    session_cm = AsyncMock()
    session_cm.__aenter__ = AsyncMock(return_value=session)
    session_cm.__aexit__ = AsyncMock(return_value=False)
    conn.pg_session_factory.return_value = session_cm

    # Mongo: db.command is async
    conn.mongo_db.command = AsyncMock(return_value={"ok": 1})

    # Qdrant: get_collections is async
    conn.qdrant_client.get_collections = AsyncMock(return_value=[])

    # Object store: disabled by default
    conn.object_store = None

    return conn


@pytest.fixture()
def checker(mock_conn: MagicMock) -> HealthChecker:
    return HealthChecker(mock_conn)


async def test_all_healthy(checker: HealthChecker) -> None:
    report = await checker.check_all()
    assert report.overall_healthy is True
    assert len(report.stores) == 4
    assert all(s.healthy for s in report.stores)


async def test_pg_down(checker: HealthChecker, mock_conn: MagicMock) -> None:
    session = AsyncMock()
    session.execute = AsyncMock(side_effect=ConnectionError("pg down"))
    session_cm = AsyncMock()
    session_cm.__aenter__ = AsyncMock(return_value=session)
    session_cm.__aexit__ = AsyncMock(return_value=False)
    mock_conn.pg_session_factory.return_value = session_cm

    report = await checker.check_all()
    assert report.overall_healthy is False
    pg = next(s for s in report.stores if s.name == "postgresql")
    assert pg.healthy is False
    assert pg.error is not None
    assert "pg down" in pg.error


async def test_mongo_down(checker: HealthChecker, mock_conn: MagicMock) -> None:
    mock_conn.mongo_db.command = AsyncMock(side_effect=ConnectionError("mongo down"))

    report = await checker.check_all()
    assert report.overall_healthy is False
    mongo = next(s for s in report.stores if s.name == "mongodb")
    assert mongo.healthy is False
    assert "mongo down" in (mongo.error or "")


async def test_qdrant_down(checker: HealthChecker, mock_conn: MagicMock) -> None:
    mock_conn.qdrant_client.get_collections = AsyncMock(
        side_effect=ConnectionError("qdrant down"),
    )

    report = await checker.check_all()
    assert report.overall_healthy is False
    qdrant = next(s for s in report.stores if s.name == "qdrant")
    assert qdrant.healthy is False
    assert "qdrant down" in (qdrant.error or "")


async def test_latency_measured(checker: HealthChecker) -> None:
    report = await checker.check_all()
    for store in report.stores:
        assert store.latency_ms >= 0


def test_store_health_model() -> None:
    sh = StoreHealth(name="test", healthy=True, latency_ms=1.5)
    assert sh.name == "test"
    assert sh.healthy is True
    assert sh.error is None


def test_health_report_overall() -> None:
    stores = [
        StoreHealth(name="a", healthy=True, latency_ms=1.0),
        StoreHealth(name="b", healthy=False, latency_ms=2.0, error="down"),
    ]
    report = HealthReport(stores=stores)
    assert report.overall_healthy is False
