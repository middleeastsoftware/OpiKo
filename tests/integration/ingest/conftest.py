"""Shared fixtures for ingest integration tests."""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from opiko.ingest.db.pg_models import (
    Base,
    DocumentStatus,
    EmbeddingStatus,
    EnrichmentStatus,
    FileType,
)
from opiko.ingest.models import Chunk, Document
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


@pytest.fixture
async def pg_session(
    pg_session_factory,
) -> AsyncGenerator[AsyncSession]:
    async with pg_session_factory() as session:
        yield session
        await session.rollback()


def make_document(**overrides) -> Document:
    defaults = dict(
        id=uuid.uuid4(),
        source="/data/test.pdf",
        content="",
        file_type=FileType.pdf,
        content_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        metadata={},
        status=DocumentStatus.pending,
        total_chunks=None,
        profile=None,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    defaults.update(overrides)
    return Document(**defaults)


def make_chunk(document_id: uuid.UUID, index: int = 0, **overrides) -> Chunk:
    defaults = dict(
        id=uuid.uuid4(),
        document_id=document_id,
        content=f"chunk {index} text",
        chunk_index=index,
        total_chunks=1,
        content_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        embedding_status=EmbeddingStatus.pending,
        enrichment_status=EnrichmentStatus.pending,
        created_at=datetime.now(UTC),
    )
    defaults.update(overrides)
    return Chunk(**defaults)
