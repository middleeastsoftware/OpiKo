"""Integration tests for QdrantVectorStore."""

import uuid
from datetime import UTC, datetime

import pytest
from qdrant_client import AsyncQdrantClient

from opiko.ingest.db.pg_models import EmbeddingStatus, EnrichmentStatus
from opiko.ingest.models import EmbeddedChunk
from opiko.ingest.repositories.vector_store import QdrantVectorStore
from opiko.shared.config import OpiKoSettings

TEST_COLLECTION = "test_embeddings"
TEST_DIMENSION = 4


@pytest.fixture
async def qdrant_client():
    settings = OpiKoSettings()
    client = AsyncQdrantClient(
        host=settings.qdrant_host, port=settings.qdrant_port
    )
    yield client
    # Cleanup
    if await client.collection_exists(TEST_COLLECTION):
        await client.delete_collection(TEST_COLLECTION)
    await client.close()


@pytest.fixture
def store(qdrant_client) -> QdrantVectorStore:
    return QdrantVectorStore(qdrant_client)


def _make_embedded_chunk(
    embedding: list[float] | None = None, **overrides
) -> EmbeddedChunk:
    defaults = dict(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        content="test content",
        chunk_index=0,
        total_chunks=1,
        content_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        embedding_status=EmbeddingStatus.completed,
        enrichment_status=EnrichmentStatus.pending,
        created_at=datetime.now(UTC),
        embedding=embedding or [0.1, 0.2, 0.3, 0.4],
        embedding_model="test-model",
    )
    defaults.update(overrides)
    return EmbeddedChunk(**defaults)


async def test_create_collection(store: QdrantVectorStore) -> None:
    await store.create_collection(TEST_COLLECTION, TEST_DIMENSION)
    assert await store.collection_exists(TEST_COLLECTION)


async def test_collection_exists_false(store: QdrantVectorStore) -> None:
    assert not await store.collection_exists("nonexistent_collection")


async def test_upsert_and_search(store: QdrantVectorStore) -> None:
    await store.create_collection(TEST_COLLECTION, TEST_DIMENSION)

    chunks = [
        _make_embedded_chunk(embedding=[1.0, 0.0, 0.0, 0.0]),
        _make_embedded_chunk(embedding=[0.0, 1.0, 0.0, 0.0]),
        _make_embedded_chunk(embedding=[0.0, 0.0, 1.0, 0.0]),
    ]
    await store.upsert(chunks, TEST_COLLECTION)

    results = await store.search(
        vector=[1.0, 0.0, 0.0, 0.0],
        collection_name=TEST_COLLECTION,
        top_k=2,
    )
    assert len(results) == 2
    assert results[0]["score"] > results[1]["score"]
    assert results[0]["chunk_id"] == str(chunks[0].id)


async def test_delete_by_ids(store: QdrantVectorStore) -> None:
    await store.create_collection(TEST_COLLECTION, TEST_DIMENSION)

    chunk = _make_embedded_chunk()
    await store.upsert([chunk], TEST_COLLECTION)

    await store.delete_by_ids([chunk.id], TEST_COLLECTION)

    results = await store.search(
        vector=chunk.embedding,
        collection_name=TEST_COLLECTION,
        top_k=10,
    )
    assert not any(r["chunk_id"] == str(chunk.id) for r in results)


async def test_delete_collection(store: QdrantVectorStore) -> None:
    await store.create_collection(TEST_COLLECTION, TEST_DIMENSION)
    assert await store.collection_exists(TEST_COLLECTION)

    await store.delete_collection(TEST_COLLECTION)
    assert not await store.collection_exists(TEST_COLLECTION)
