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
from opiko.ingest.models import Chunk, Document, EmbeddedChunk
from opiko.ingest.repositories.mongo_enrichment import MongoEnrichmentRepo
from opiko.ingest.repositories.mongo_metadata import MongoMetadataRepo
from opiko.ingest.repositories.pg_chunk import PgChunkRepo
from opiko.ingest.repositories.pg_document import PgDocumentRepo
from opiko.ingest.repositories.pg_job import PgJobRepo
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


def _make_chunks(document_id: uuid.UUID, count: int = 3) -> list[Chunk]:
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


def _make_embedded_chunks(
    document_id: uuid.UUID, count: int = 3
) -> list[EmbeddedChunk]:
    return [
        EmbeddedChunk(
            id=uuid.uuid4(),
            document_id=document_id,
            content=f"chunk {i}",
            chunk_index=i,
            total_chunks=count,
            content_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            embedding_status=EmbeddingStatus.pending,
            enrichment_status=EnrichmentStatus.pending,
            created_at=datetime.now(UTC),
            embedding=[0.1] * 384,
            embedding_model="test-model",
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
    doc_repo = AsyncMock(spec=PgDocumentRepo)
    chunk_repo = AsyncMock(spec=PgChunkRepo)
    job_repo = AsyncMock(spec=PgJobRepo)
    metadata_repo = AsyncMock(spec=MongoMetadataRepo)
    enrichment_repo = AsyncMock(spec=MongoEnrichmentRepo)
    vector_store = AsyncMock(spec=BaseVectorStore)
    settings = OpiKoSettings()

    # Mock _factory to return the session
    doc_repo._factory = MagicMock(return_value=mock_session)
    # doc_repo.create should return the document passed to it
    doc_repo.create = AsyncMock(side_effect=lambda doc, **kw: doc)

    return StoreCoordinator(
        pg_document_repo=doc_repo,
        pg_chunk_repo=chunk_repo,
        pg_job_repo=job_repo,
        mongo_metadata_repo=metadata_repo,
        mongo_enrichment_repo=enrichment_repo,
        vector_store=vector_store,
        settings=settings,
    )


# -- ingest_document --


async def test_ingest_document_happy_path(
    coordinator: StoreCoordinator,
    mock_session: AsyncMock,
) -> None:
    doc = _make_doc()
    chunks = _make_chunks(doc.id)
    metadata = {"file_size": 1024}

    result = await coordinator.ingest_document(doc, chunks, metadata)

    assert result is not None
    coordinator._doc_repo.create.assert_awaited_once_with(  # type: ignore[union-attr]
        doc,
        session=mock_session,
    )
    coordinator._chunk_repo.bulk_insert.assert_awaited_once_with(  # type: ignore[union-attr]
        chunks,
        session=mock_session,
    )
    coordinator._metadata_repo.upsert.assert_awaited_once_with(  # type: ignore[union-attr]
        doc.id,
        metadata,
    )
    mock_session.commit.assert_awaited_once()


async def test_ingest_document_mongo_failure(
    coordinator: StoreCoordinator,
    mock_session: AsyncMock,
) -> None:
    """Mongo failure triggers PG rollback, compensation, and re-raise."""
    doc = _make_doc()
    chunks = _make_chunks(doc.id)

    coordinator._metadata_repo.upsert.side_effect = RuntimeError("Mongo down")  # type: ignore[union-attr]

    with pytest.raises(StoreError):
        await coordinator.ingest_document(doc, chunks, {})

    mock_session.rollback.assert_awaited_once()
    mock_session.commit.assert_not_awaited()
    coordinator._metadata_repo.delete.assert_awaited_once_with(doc.id)  # type: ignore[union-attr]
    mock_session.close.assert_awaited_once()


async def test_ingest_document_pg_failure(
    coordinator: StoreCoordinator,
    mock_session: AsyncMock,
) -> None:
    """PG failure triggers compensation; Mongo upsert never called."""
    doc = _make_doc()
    chunks = _make_chunks(doc.id)

    coordinator._doc_repo.create.side_effect = RuntimeError("PG down")  # type: ignore[union-attr]

    with pytest.raises(StoreError):
        await coordinator.ingest_document(doc, chunks, {})

    mock_session.rollback.assert_awaited_once()
    mock_session.commit.assert_not_awaited()
    coordinator._metadata_repo.upsert.assert_not_awaited()  # type: ignore[union-attr]
    mock_session.close.assert_awaited_once()


async def test_ingest_document_compensation_suppresses_error(
    coordinator: StoreCoordinator,
    mock_session: AsyncMock,
) -> None:
    """If compensating Mongo delete also fails, it's suppressed."""
    doc = _make_doc()
    chunks = _make_chunks(doc.id)

    coordinator._metadata_repo.upsert.side_effect = RuntimeError("Mongo down")  # type: ignore[union-attr]
    coordinator._metadata_repo.delete.side_effect = RuntimeError("Also down")  # type: ignore[union-attr]

    with pytest.raises(StoreError):
        await coordinator.ingest_document(doc, chunks, {})

    mock_session.rollback.assert_awaited_once()
    mock_session.close.assert_awaited_once()


# -- ingest_batch --


async def test_ingest_batch_below_threshold(
    coordinator: StoreCoordinator,
) -> None:
    """All documents processed when below threshold."""
    docs_and_chunks = []
    for _ in range(3):
        doc = _make_doc()
        chunks = _make_chunks(doc.id, count=2)
        docs_and_chunks.append((doc, chunks))

    succeeded, errors = await coordinator.ingest_batch(docs_and_chunks)

    assert len(succeeded) == 3
    assert len(errors) == 0


async def test_ingest_batch_above_threshold(
    coordinator: StoreCoordinator,
) -> None:
    """All documents processed when above threshold."""
    docs_and_chunks = []
    for _ in range(5):
        doc = _make_doc()
        chunks = _make_chunks(doc.id, count=30)
        docs_and_chunks.append((doc, chunks))

    succeeded, errors = await coordinator.ingest_batch(docs_and_chunks)

    assert len(succeeded) == 5
    assert len(errors) == 0


async def test_ingest_batch_partial_failure(
    coordinator: StoreCoordinator,
) -> None:
    """Failed docs collected as errors; remaining docs succeed."""
    docs = [_make_doc() for _ in range(3)]
    docs_and_chunks = [(d, _make_chunks(d.id, count=2)) for d in docs]

    # Make the second doc fail
    call_count = 0

    async def fail_on_second(doc: Document, **kw: object) -> Document:
        nonlocal call_count
        call_count += 1
        if call_count == 2:
            raise RuntimeError("PG error on doc 2")
        return doc

    coordinator._doc_repo.create.side_effect = fail_on_second  # type: ignore[union-attr]

    succeeded, errors = await coordinator.ingest_batch(docs_and_chunks)

    assert len(succeeded) == 2
    assert len(errors) == 1
    assert errors[0].document_id == docs[1].id


# -- write_embeddings --


async def test_write_embeddings_happy_path(
    coordinator: StoreCoordinator,
) -> None:
    doc_id = uuid.uuid4()
    embedded = _make_embedded_chunks(doc_id, count=5)

    written = await coordinator.write_embeddings(embedded, "test-collection")

    assert written == 5
    coordinator._vector_store.upsert.assert_awaited_once()  # type: ignore[union-attr]
    coordinator._chunk_repo.update_embedding_status.assert_awaited_once()  # type: ignore[union-attr]


async def test_write_embeddings_batch_failure(
    coordinator: StoreCoordinator,
) -> None:
    """Failed batch marked as failed; next batch continues."""
    doc_id = uuid.uuid4()
    # 80 chunks with batch_size=50 → 2 batches
    embedded = _make_embedded_chunks(doc_id, count=80)

    call_count = 0

    async def fail_first_batch(*args: object, **kw: object) -> None:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise RuntimeError("Qdrant down")

    coordinator._vector_store.upsert.side_effect = fail_first_batch  # type: ignore[union-attr]

    written = await coordinator.write_embeddings(embedded, "test-collection")

    assert written == 30  # Only second batch (30 chunks) succeeded
    assert coordinator._chunk_repo.update_embedding_status.await_count == 2  # type: ignore[union-attr]


# -- delete_document --


async def test_delete_document_happy_path(
    coordinator: StoreCoordinator,
) -> None:
    doc_id = uuid.uuid4()
    chunks = _make_chunks(doc_id, count=2)
    coordinator._chunk_repo.get_by_document.return_value = chunks  # type: ignore[union-attr]

    await coordinator.delete_document(doc_id)

    coordinator._chunk_repo.get_by_document.assert_awaited_once_with(doc_id)  # type: ignore[union-attr]
    coordinator._vector_store.delete_by_ids.assert_awaited_once()  # type: ignore[union-attr]
    coordinator._enrichment_repo.delete_by_document.assert_awaited_once_with(doc_id)  # type: ignore[union-attr]
    coordinator._metadata_repo.delete.assert_awaited_once_with(doc_id)  # type: ignore[union-attr]
    coordinator._doc_repo.delete.assert_awaited_once_with(doc_id)  # type: ignore[union-attr]


async def test_delete_document_qdrant_failure(
    coordinator: StoreCoordinator,
) -> None:
    """Qdrant failure logs warning; PG + Mongo still deleted."""
    doc_id = uuid.uuid4()
    chunks = _make_chunks(doc_id, count=2)
    coordinator._chunk_repo.get_by_document.return_value = chunks  # type: ignore[union-attr]
    coordinator._vector_store.delete_by_ids.side_effect = RuntimeError("Qdrant down")  # type: ignore[union-attr]

    await coordinator.delete_document(doc_id)

    # Qdrant failed but others still called
    coordinator._enrichment_repo.delete_by_document.assert_awaited_once_with(doc_id)  # type: ignore[union-attr]
    coordinator._metadata_repo.delete.assert_awaited_once_with(doc_id)  # type: ignore[union-attr]
    coordinator._doc_repo.delete.assert_awaited_once_with(doc_id)  # type: ignore[union-attr]


# -- adaptive batching --


async def test_ingest_document_small_batch(
    coordinator: StoreCoordinator,
    mock_session: AsyncMock,
) -> None:
    """Chunks below threshold -> single bulk_insert call."""
    doc = _make_doc()
    chunks = _make_chunks(doc.id, count=10)

    await coordinator.ingest_document(doc, chunks, {})

    coordinator._chunk_repo.bulk_insert.assert_awaited_once_with(  # type: ignore[union-attr]
        chunks,
        session=mock_session,
    )


async def test_ingest_document_large_batch(
    coordinator: StoreCoordinator,
    mock_session: AsyncMock,
) -> None:
    """Chunks at/above threshold -> multiple bulk_insert calls."""
    doc = _make_doc()
    # Default threshold=100, batch_size=50 -> 3 calls for 120 chunks
    chunks = _make_chunks(doc.id, count=120)

    await coordinator.ingest_document(doc, chunks, {})

    calls = coordinator._chunk_repo.bulk_insert.await_args_list  # type: ignore[union-attr]
    assert len(calls) == 3
    assert len(calls[0].args[0]) == 50
    assert len(calls[1].args[0]) == 50
    assert len(calls[2].args[0]) == 20
