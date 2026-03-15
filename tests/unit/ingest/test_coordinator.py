"""Unit tests for StoreCoordinator with mocked repos."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from opiko.ingest.coordinator import StoreCoordinator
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
from opiko.ingest.repositories.vector_store import BaseVectorStore
from opiko.shared.config import OpiKoSettings
from opiko.shared.exceptions import StoreError


def _make_doc(**overrides: object) -> Document:
    defaults: dict[str, object] = dict(
        id=uuid.uuid4(),
        source="/data/test.pdf",
        content="hello",
        file_type=FileType.pdf,
        content_hash="a" * 64,
        metadata={},
        status=DocumentStatus.pending,
        total_chunks=None,
        profile=None,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    defaults.update(overrides)
    return Document(**defaults)  # type: ignore[arg-type]


def _make_chunks(
    document_id: uuid.UUID, count: int = 3
) -> list[Chunk]:
    return [
        Chunk(
            id=uuid.uuid4(),
            document_id=document_id,
            content=f"chunk {i}",
            chunk_index=i,
            total_chunks=count,
            content_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            embedding_status=EmbeddingStatus.pending,
            enrichment_status=EnrichmentStatus.pending,
            created_at=datetime.now(UTC),
        )
        for i in range(count)
    ]


@pytest.fixture
def mock_session() -> AsyncMock:
    session = AsyncMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    session.close = AsyncMock()
    return session


@pytest.fixture
def coordinator(mock_session: AsyncMock) -> StoreCoordinator:
    # async_sessionmaker.__call__ is synchronous, so use MagicMock
    session_factory = MagicMock(return_value=mock_session)

    doc_repo = AsyncMock(spec=PgDocumentRepo)
    chunk_repo = AsyncMock(spec=PgChunkRepo)
    metadata_repo = AsyncMock(spec=MongoMetadataRepo)
    enrichment_repo = AsyncMock(spec=MongoEnrichmentRepo)
    vector_store = AsyncMock(spec=BaseVectorStore)
    settings = OpiKoSettings()

    return StoreCoordinator(
        session_factory=session_factory,
        doc_repo=doc_repo,
        chunk_repo=chunk_repo,
        metadata_repo=metadata_repo,
        enrichment_repo=enrichment_repo,
        vector_store=vector_store,
        settings=settings,
    )


# -- write_document --


async def test_write_document_success(
    coordinator: StoreCoordinator,
    mock_session: AsyncMock,
) -> None:
    doc = _make_doc()
    chunks = _make_chunks(doc.id)
    metadata = {"file_size": 1024}

    await coordinator.write_document(doc, chunks, metadata)

    coordinator._doc_repo.create.assert_awaited_once_with(  # type: ignore[union-attr]
        doc, session=mock_session
    )
    coordinator._chunk_repo.bulk_insert.assert_awaited_once_with(  # type: ignore[union-attr]
        chunks, session=mock_session
    )
    coordinator._metadata_repo.upsert.assert_awaited_once_with(  # type: ignore[union-attr]
        doc.id, metadata
    )
    mock_session.commit.assert_awaited_once()
    mock_session.close.assert_awaited_once()


async def test_write_document_pg_failure_rollback(
    coordinator: StoreCoordinator,
    mock_session: AsyncMock,
) -> None:
    doc = _make_doc()
    chunks = _make_chunks(doc.id)

    coordinator._doc_repo.create.side_effect = RuntimeError("PG down")  # type: ignore[union-attr]

    with pytest.raises(StoreError):
        await coordinator.write_document(doc, chunks, {})

    mock_session.rollback.assert_awaited_once()
    mock_session.commit.assert_not_awaited()
    coordinator._metadata_repo.delete.assert_awaited_once_with(doc.id)  # type: ignore[union-attr]
    mock_session.close.assert_awaited_once()


async def test_write_document_mongo_failure_compensation(
    coordinator: StoreCoordinator,
    mock_session: AsyncMock,
) -> None:
    doc = _make_doc()
    chunks = _make_chunks(doc.id)

    coordinator._metadata_repo.upsert.side_effect = RuntimeError("Mongo down")  # type: ignore[union-attr]

    with pytest.raises(StoreError):
        await coordinator.write_document(doc, chunks, {})

    mock_session.rollback.assert_awaited_once()
    mock_session.commit.assert_not_awaited()
    # Compensating delete is called (and suppressed if it also fails)
    coordinator._metadata_repo.delete.assert_awaited_once_with(doc.id)  # type: ignore[union-attr]
    mock_session.close.assert_awaited_once()


async def test_write_document_mongo_compensation_suppresses_error(
    coordinator: StoreCoordinator,
    mock_session: AsyncMock,
) -> None:
    """If compensating Mongo delete also fails, it's suppressed."""
    doc = _make_doc()
    chunks = _make_chunks(doc.id)

    coordinator._metadata_repo.upsert.side_effect = RuntimeError("Mongo down")  # type: ignore[union-attr]
    coordinator._metadata_repo.delete.side_effect = RuntimeError("Also down")  # type: ignore[union-attr]

    with pytest.raises(StoreError):
        await coordinator.write_document(doc, chunks, {})

    mock_session.rollback.assert_awaited_once()
    mock_session.close.assert_awaited_once()


async def test_write_document_small_batch(
    coordinator: StoreCoordinator,
    mock_session: AsyncMock,
) -> None:
    """Chunks below threshold → single bulk_insert call."""
    doc = _make_doc()
    chunks = _make_chunks(doc.id, count=10)

    await coordinator.write_document(doc, chunks, {})

    coordinator._chunk_repo.bulk_insert.assert_awaited_once_with(  # type: ignore[union-attr]
        chunks, session=mock_session
    )


async def test_write_document_large_batch(
    coordinator: StoreCoordinator,
    mock_session: AsyncMock,
) -> None:
    """Chunks at/above threshold → multiple bulk_insert calls."""
    doc = _make_doc()
    # Default threshold=100, batch_size=50 → 3 calls for 120 chunks
    chunks = _make_chunks(doc.id, count=120)

    await coordinator.write_document(doc, chunks, {})

    calls = coordinator._chunk_repo.bulk_insert.await_args_list  # type: ignore[union-attr]
    assert len(calls) == 3
    assert len(calls[0].args[0]) == 50
    assert len(calls[1].args[0]) == 50
    assert len(calls[2].args[0]) == 20


# -- delete_document --


async def test_delete_document(
    coordinator: StoreCoordinator,
) -> None:
    doc_id = uuid.uuid4()
    chunk = _make_chunks(doc_id, count=2)
    coordinator._chunk_repo.get_by_document.return_value = chunk  # type: ignore[union-attr]

    await coordinator.delete_document(doc_id)

    coordinator._chunk_repo.get_by_document.assert_awaited_once_with(doc_id)  # type: ignore[union-attr]
    coordinator._vector_store.delete_by_ids.assert_awaited_once()  # type: ignore[union-attr]
    coordinator._enrichment_repo.delete_by_document.assert_awaited_once_with(doc_id)  # type: ignore[union-attr]
    coordinator._metadata_repo.delete.assert_awaited_once_with(doc_id)  # type: ignore[union-attr]
    coordinator._doc_repo.delete.assert_awaited_once_with(doc_id)  # type: ignore[union-attr]


# -- update_document --


async def test_update_document_calls_delete_then_write(
    coordinator: StoreCoordinator,
    mock_session: AsyncMock,
) -> None:
    doc = _make_doc()
    chunks = _make_chunks(doc.id)
    coordinator._chunk_repo.get_by_document.return_value = []  # type: ignore[union-attr]

    await coordinator.update_document(doc, chunks, {"v": 2})

    # delete_document was called (doc_repo.delete for the delete phase)
    coordinator._doc_repo.delete.assert_awaited_once_with(doc.id)  # type: ignore[union-attr]
    # write_document was called (doc_repo.create for the write phase)
    coordinator._doc_repo.create.assert_awaited_once_with(  # type: ignore[union-attr]
        doc, session=mock_session
    )
