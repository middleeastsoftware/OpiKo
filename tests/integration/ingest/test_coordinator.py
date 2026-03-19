"""Integration tests for StoreCoordinator with real PG + Mongo."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from motor.motor_asyncio import AsyncIOMotorDatabase
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from opiko.ingest.coordinator import StoreCoordinator
from opiko.ingest.db.mongo_client import create_mongo_client, get_mongo_database
from opiko.ingest.db.pg_models import (
    DocumentStatus,
    EmbeddingStatus,
    EnrichmentStatus,
    FileType,
)
from opiko.ingest.models import Chunk, Document
from opiko.ingest.repositories.mongo_enrichment import MongoEnrichmentRepo
from opiko.ingest.repositories.mongo_metadata import MongoMetadataRepo
from opiko.ingest.repositories.pg_chunk import PgChunkRepo
from opiko.ingest.repositories.pg_document import PgDocumentRepo
from opiko.ingest.repositories.pg_job import PgJobRepo
from opiko.ingest.repositories.vector_store import BaseVectorStore
from opiko.shared.config import OpiKoSettings
from opiko.shared.exceptions import StoreError

# -- Fixtures --


@pytest.fixture
async def mongo_db():
    settings = OpiKoSettings(mongo_database="opiko_test_coordinator")
    client = create_mongo_client(settings)
    db = get_mongo_database(client, settings)
    yield db
    await client.drop_database("opiko_test_coordinator")
    client.close()


@pytest.fixture
def metadata_repo(mongo_db: AsyncIOMotorDatabase) -> MongoMetadataRepo:  # type: ignore[type-arg]
    return MongoMetadataRepo(mongo_db)


@pytest.fixture
def enrichment_repo(mongo_db: AsyncIOMotorDatabase) -> MongoEnrichmentRepo:  # type: ignore[type-arg]
    return MongoEnrichmentRepo(mongo_db)


@pytest.fixture
def doc_repo(pg_session_factory: async_sessionmaker[AsyncSession]) -> PgDocumentRepo:
    return PgDocumentRepo(pg_session_factory)


@pytest.fixture
def chunk_repo(pg_session_factory: async_sessionmaker[AsyncSession]) -> PgChunkRepo:
    return PgChunkRepo(pg_session_factory)


@pytest.fixture
def job_repo(pg_session_factory: async_sessionmaker[AsyncSession]) -> PgJobRepo:
    return PgJobRepo(pg_session_factory)


@pytest.fixture
def vector_store() -> AsyncMock:
    return AsyncMock(spec=BaseVectorStore)


@pytest.fixture
def coordinator(
    doc_repo: PgDocumentRepo,
    chunk_repo: PgChunkRepo,
    job_repo: PgJobRepo,
    metadata_repo: MongoMetadataRepo,
    enrichment_repo: MongoEnrichmentRepo,
    vector_store: AsyncMock,
) -> StoreCoordinator:
    return StoreCoordinator(
        pg_document_repo=doc_repo,
        pg_chunk_repo=chunk_repo,
        pg_job_repo=job_repo,
        mongo_metadata_repo=metadata_repo,
        mongo_enrichment_repo=enrichment_repo,
        vector_store=vector_store,
        settings=OpiKoSettings(),
    )


# -- Helpers --


def _make_doc(**overrides: object) -> Document:
    defaults: dict[str, object] = dict(
        id=uuid.uuid4(),
        source="/data/test.pdf",
        content="hello world",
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
    return Document(**defaults)  # type: ignore[arg-type]


def _make_chunks(document_id: uuid.UUID, count: int = 3) -> list[Chunk]:
    return [
        Chunk(
            id=uuid.uuid4(),
            document_id=document_id,
            content=f"chunk {i} content",
            chunk_index=i,
            total_chunks=count,
            content_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            embedding_status=EmbeddingStatus.pending,
            enrichment_status=EnrichmentStatus.pending,
            created_at=datetime.now(UTC),
        )
        for i in range(count)
    ]


# -- Tests --


async def test_ingest_document_creates_in_pg_and_mongo(
    coordinator: StoreCoordinator,
    doc_repo: PgDocumentRepo,
    chunk_repo: PgChunkRepo,
    metadata_repo: MongoMetadataRepo,
) -> None:
    doc = _make_doc()
    chunks = _make_chunks(doc.id, count=3)
    metadata = {"file_size": 2048, "author": "test"}

    result = await coordinator.ingest_document(doc, chunks, metadata)

    assert result is not None

    # Verify PG document
    pg_doc = await doc_repo.get_by_id(doc.id)
    assert pg_doc is not None
    assert pg_doc.source == doc.source

    # Verify PG chunks
    pg_chunks = await chunk_repo.get_by_document(doc.id)
    assert len(pg_chunks) == 3

    # Verify Mongo metadata
    mongo_meta = await metadata_repo.get(doc.id)
    assert mongo_meta is not None
    assert mongo_meta["file_size"] == 2048


async def test_ingest_document_mongo_failure_rollback(
    coordinator: StoreCoordinator,
    doc_repo: PgDocumentRepo,
    metadata_repo: MongoMetadataRepo,
) -> None:
    """If Mongo fails, nothing remains in PG."""
    doc = _make_doc()
    chunks = _make_chunks(doc.id, count=2)

    # Force Mongo to fail
    coordinator._metadata_repo = AsyncMock(spec=MongoMetadataRepo)
    coordinator._metadata_repo.upsert.side_effect = RuntimeError("Mongo down")

    with pytest.raises(StoreError):
        await coordinator.ingest_document(doc, chunks, {"key": "val"})

    # PG should be rolled back
    assert await doc_repo.get_by_id(doc.id) is None


async def test_ingest_batch_all_present(
    coordinator: StoreCoordinator,
    doc_repo: PgDocumentRepo,
) -> None:
    docs_and_chunks = []
    for _ in range(3):
        doc = _make_doc()
        chunks = _make_chunks(doc.id, count=2)
        docs_and_chunks.append((doc, chunks))

    succeeded, errors = await coordinator.ingest_batch(docs_and_chunks)

    assert len(succeeded) == 3
    assert len(errors) == 0

    # All docs in PG
    for doc, _ in docs_and_chunks:
        pg_doc = await doc_repo.get_by_id(doc.id)
        assert pg_doc is not None


async def test_delete_document_cleans_all(
    coordinator: StoreCoordinator,
    doc_repo: PgDocumentRepo,
    chunk_repo: PgChunkRepo,
    metadata_repo: MongoMetadataRepo,
    enrichment_repo: MongoEnrichmentRepo,
) -> None:
    doc = _make_doc()
    chunks = _make_chunks(doc.id, count=2)
    metadata = {"source": "test"}

    await coordinator.ingest_document(doc, chunks, metadata)

    # Also write some enrichments to verify cleanup
    for c in chunks:
        await enrichment_repo.upsert(
            c.id,
            {"chunk_id": str(c.id), "document_id": str(doc.id), "summary": "s"},
        )

    await coordinator.delete_document(doc.id)

    # Verify all stores are empty
    assert await doc_repo.get_by_id(doc.id) is None
    assert await chunk_repo.get_by_document(doc.id) == []
    assert await metadata_repo.get(doc.id) is None
    assert await enrichment_repo.get_by_document(doc.id) == []


async def test_write_large_doc_batching(
    coordinator: StoreCoordinator,
    chunk_repo: PgChunkRepo,
) -> None:
    """Write 150 chunks -- exercises micro-batching (threshold=100, batch=50)."""
    doc = _make_doc()
    chunks = _make_chunks(doc.id, count=150)

    await coordinator.ingest_document(doc, chunks, {})

    pg_chunks = await chunk_repo.get_by_document(doc.id)
    assert len(pg_chunks) == 150
