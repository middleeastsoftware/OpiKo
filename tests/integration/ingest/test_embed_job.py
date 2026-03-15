"""Integration tests for EmbedJob with real PG + Qdrant."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, PropertyMock

import pytest
from qdrant_client import AsyncQdrantClient

from opiko.ingest.db.pg_models import EmbeddingStatus
from opiko.ingest.jobs.embed_job import EmbedJob
from opiko.ingest.repositories.pg_chunk import PgChunkRepo
from opiko.ingest.repositories.pg_document import PgDocumentRepo
from opiko.ingest.repositories.vector_store import (
    QdrantVectorStore,
)
from opiko.shared.config import OpiKoSettings

from .conftest import make_chunk, make_document


@pytest.fixture
async def qdrant_store(settings: OpiKoSettings):  # type: ignore[no-untyped-def]
    client = AsyncQdrantClient(
        host=settings.qdrant_host,
        port=settings.qdrant_port,
    )
    store = QdrantVectorStore(client)
    yield store
    # Clean up test collections
    collections = await client.get_collections()
    for c in collections.collections:
        if c.name.startswith("opiko_test"):
            await client.delete_collection(c.name)
    await client.close()


def _mock_embedder(
    model: str = "test-model",
    dims: int = 3,
) -> MagicMock:
    embedder = MagicMock()
    type(embedder).model_name = PropertyMock(
        return_value=model,
    )
    type(embedder).dimensions = PropertyMock(
        return_value=dims,
    )
    embedder.embed = AsyncMock(
        side_effect=lambda texts: [
            [0.1, 0.2, 0.3] for _ in texts
        ],
    )
    return embedder


async def test_embed_job_with_real_pg(
    pg_session_factory,  # type: ignore[no-untyped-def]
    qdrant_store: QdrantVectorStore,
    settings: OpiKoSettings,
) -> None:
    """Insert chunks in PG, run embed job, verify status update."""
    doc_repo = PgDocumentRepo(pg_session_factory)
    chunk_repo = PgChunkRepo(pg_session_factory)

    doc = make_document()
    await doc_repo.create(doc)

    chunks = [
        make_chunk(doc.id, i, total_chunks=3)
        for i in range(3)
    ]
    await chunk_repo.bulk_insert(chunks)

    embedder = _mock_embedder()
    job = EmbedJob(
        embedder=embedder,
        chunk_repo=chunk_repo,
        vector_store=qdrant_store,
        settings=settings,
    )

    total = await job.run()
    assert total == 3

    # Verify chunks updated to completed
    for _chunk in chunks:
        updated = await chunk_repo.get_by_document(doc.id)
        for u in updated:
            assert u.embedding_status == EmbeddingStatus.completed


async def test_embed_job_no_pending(
    pg_session_factory,  # type: ignore[no-untyped-def]
    qdrant_store: QdrantVectorStore,
    settings: OpiKoSettings,
) -> None:
    """No pending chunks → returns 0."""
    chunk_repo = PgChunkRepo(pg_session_factory)
    embedder = _mock_embedder()

    job = EmbedJob(
        embedder=embedder,
        chunk_repo=chunk_repo,
        vector_store=qdrant_store,
        settings=settings,
    )

    total = await job.run()
    assert total == 0
