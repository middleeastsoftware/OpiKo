"""Shared fixtures for retrieve integration tests."""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

import opiko.retrieve.db.pg_models  # noqa: F401  # register SearchLogModel
from opiko.ingest.db.pg_models import Base
from opiko.shared.config import OpiKoSettings


@pytest.fixture
def settings() -> OpiKoSettings:
    return OpiKoSettings()


@pytest.fixture
async def pg_engine(settings: OpiKoSettings):
    engine = create_async_engine(settings.pg_dsn, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture
async def pg_session_factory(
    pg_engine,
) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(pg_engine, expire_on_commit=False)
