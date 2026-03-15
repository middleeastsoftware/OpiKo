"""Integration tests for PgChunkRepo."""

import pytest

from opiko.ingest.db.pg_models import EmbeddingStatus, EnrichmentStatus
from opiko.ingest.repositories.pg_chunk import PgChunkRepo
from opiko.ingest.repositories.pg_document import PgDocumentRepo

from .conftest import make_chunk, make_document


@pytest.fixture
def doc_repo(pg_session_factory) -> PgDocumentRepo:
    return PgDocumentRepo(pg_session_factory)


@pytest.fixture
def repo(pg_session_factory) -> PgChunkRepo:
    return PgChunkRepo(pg_session_factory)


async def test_bulk_insert_and_get_by_document(
    doc_repo: PgDocumentRepo, repo: PgChunkRepo
) -> None:
    doc = make_document()
    await doc_repo.create(doc)

    chunks = [make_chunk(doc.id, i) for i in range(5)]
    await repo.bulk_insert(chunks)

    fetched = await repo.get_by_document(doc.id)
    assert len(fetched) == 5
    assert [c.chunk_index for c in fetched] == [0, 1, 2, 3, 4]


async def test_get_pending_embedding(
    doc_repo: PgDocumentRepo, repo: PgChunkRepo
) -> None:
    doc = make_document()
    await doc_repo.create(doc)

    chunks = [make_chunk(doc.id, 0)]
    await repo.bulk_insert(chunks)

    pending = await repo.get_pending_embedding(limit=10)
    assert any(c.id == chunks[0].id for c in pending)


async def test_get_pending_enrichment(
    doc_repo: PgDocumentRepo, repo: PgChunkRepo
) -> None:
    doc = make_document()
    await doc_repo.create(doc)

    chunks = [make_chunk(doc.id, 0)]
    await repo.bulk_insert(chunks)

    pending = await repo.get_pending_enrichment(limit=10)
    assert any(c.id == chunks[0].id for c in pending)


async def test_update_embedding_status(
    doc_repo: PgDocumentRepo, repo: PgChunkRepo
) -> None:
    doc = make_document()
    await doc_repo.create(doc)

    chunk = make_chunk(doc.id, 0)
    await repo.bulk_insert([chunk])

    await repo.update_embedding_status(
        [chunk.id], EmbeddingStatus.completed, model="text-embedding-3-small"
    )
    fetched = await repo.get_by_document(doc.id)
    assert fetched[0].embedding_status == EmbeddingStatus.completed


async def test_update_enrichment_status(
    doc_repo: PgDocumentRepo, repo: PgChunkRepo
) -> None:
    doc = make_document()
    await doc_repo.create(doc)

    chunk = make_chunk(doc.id, 0)
    await repo.bulk_insert([chunk])

    await repo.update_enrichment_status(
        [chunk.id], EnrichmentStatus.completed
    )
    fetched = await repo.get_by_document(doc.id)
    assert fetched[0].enrichment_status == EnrichmentStatus.completed


async def test_delete_by_document(
    doc_repo: PgDocumentRepo, repo: PgChunkRepo
) -> None:
    doc = make_document()
    await doc_repo.create(doc)
    await repo.bulk_insert([make_chunk(doc.id, i) for i in range(3)])

    count = await repo.delete_by_document(doc.id)
    assert count == 3
    assert await repo.get_by_document(doc.id) == []
