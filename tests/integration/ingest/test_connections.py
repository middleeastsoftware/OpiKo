"""Integration tests for ConnectionManager."""

import pytest

from opiko.ingest.db.connections import ConnectionManager
from opiko.shared.config import OpiKoSettings


@pytest.fixture
def settings() -> OpiKoSettings:
    return OpiKoSettings()


async def test_connection_manager_lifecycle(settings: OpiKoSettings) -> None:
    cm = ConnectionManager(settings)
    await cm.initialize()

    assert cm.pg_session_factory is not None
    assert cm.mongo_db is not None
    assert cm.qdrant_client is not None

    await cm.close()


async def test_connection_manager_context_manager(
    settings: OpiKoSettings,
) -> None:
    async with ConnectionManager(settings) as cm:
        assert cm.pg_session_factory is not None
        assert cm.mongo_db is not None
        assert cm.qdrant_client is not None
