from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from opiko.ingest.db.connections import ConnectionManager
from opiko.shared.config import OpiKoSettings


@pytest.fixture
def settings() -> OpiKoSettings:
    return OpiKoSettings(_env_file=None)


async def test_initialize_tracks_store_readiness(settings: OpiKoSettings):
    """ConnectionManager should track which stores initialized successfully."""
    cm = ConnectionManager(settings)
    assert cm.store_status == {}

    with (
        patch("opiko.ingest.db.connections.create_engine"),
        patch("opiko.ingest.db.connections.create_session_factory") as mock_sf,
        patch("opiko.ingest.db.connections.create_mongo_client") as mock_mc,
        patch("opiko.ingest.db.connections.get_mongo_database") as mock_mdb,
        patch(
            "opiko.ingest.db.connections.ensure_mongo_indexes",
            new_callable=AsyncMock,
        ),
        patch("opiko.ingest.db.connections.AsyncQdrantClient"),
    ):
        mock_sf.return_value = MagicMock()
        mock_mc.return_value = MagicMock()
        mock_mdb.return_value = MagicMock()
        await cm.initialize()

    assert cm.store_status["postgresql"] is True
    assert cm.store_status["mongodb"] is True
    assert cm.store_status["qdrant"] is True


async def test_initialize_survives_mongo_failure(settings: OpiKoSettings):
    """App should start even if MongoDB is unavailable."""
    cm = ConnectionManager(settings)

    with (
        patch("opiko.ingest.db.connections.create_engine"),
        patch("opiko.ingest.db.connections.create_session_factory") as mock_sf,
        patch("opiko.ingest.db.connections.create_mongo_client") as mock_mc,
        patch("opiko.ingest.db.connections.get_mongo_database") as mock_mdb,
        patch(
            "opiko.ingest.db.connections.ensure_mongo_indexes",
            new_callable=AsyncMock,
            side_effect=Exception("Authentication failed."),
        ),
        patch("opiko.ingest.db.connections.AsyncQdrantClient"),
    ):
        mock_sf.return_value = MagicMock()
        mock_mc.return_value = MagicMock()
        mock_mdb.return_value = MagicMock()
        await cm.initialize()

    assert cm.store_status["postgresql"] is True
    assert cm.store_status["mongodb"] is False
    assert cm.store_status["qdrant"] is True


async def test_initialize_survives_pg_failure(settings: OpiKoSettings):
    """App should start even if PostgreSQL is unavailable."""
    cm = ConnectionManager(settings)

    with (
        patch(
            "opiko.ingest.db.connections.create_engine",
            side_effect=Exception("Connection refused"),
        ),
        patch("opiko.ingest.db.connections.create_mongo_client") as mock_mc,
        patch("opiko.ingest.db.connections.get_mongo_database") as mock_mdb,
        patch(
            "opiko.ingest.db.connections.ensure_mongo_indexes",
            new_callable=AsyncMock,
        ),
        patch("opiko.ingest.db.connections.AsyncQdrantClient"),
    ):
        mock_mc.return_value = MagicMock()
        mock_mdb.return_value = MagicMock()
        await cm.initialize()

    assert cm.store_status["postgresql"] is False
    assert cm.store_status["mongodb"] is True
    assert cm.store_status["qdrant"] is True


async def test_initialize_survives_all_stores_down(settings: OpiKoSettings):
    """App should start even if all stores are down."""
    cm = ConnectionManager(settings)

    with (
        patch(
            "opiko.ingest.db.connections.create_engine",
            side_effect=Exception("PG down"),
        ),
        patch(
            "opiko.ingest.db.connections.create_mongo_client",
            side_effect=Exception("Mongo down"),
        ),
        patch(
            "opiko.ingest.db.connections.AsyncQdrantClient",
            side_effect=Exception("Qdrant down"),
        ),
    ):
        await cm.initialize()

    assert cm.store_status["postgresql"] is False
    assert cm.store_status["mongodb"] is False
    assert cm.store_status["qdrant"] is False
