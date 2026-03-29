"""Tests for QuantizedQdrantVectorStore wrapper."""

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import numpy as np
import pytest

from opiko.ingest.db.pg_models import EmbeddingStatus, EnrichmentStatus
from opiko.ingest.models import EmbeddedChunk
from opiko.quantize.vector_store import QuantizedVectorStoreWrapper


def _make_embedded_chunk(
    dimension: int,
    rng: np.random.Generator,
    **overrides: object,
) -> EmbeddedChunk:
    """Create an EmbeddedChunk with a random normalized embedding."""
    vec = rng.standard_normal(dimension)
    vec = vec / np.linalg.norm(vec)
    defaults: dict[str, object] = {
        "id": uuid.uuid4(),
        "document_id": uuid.uuid4(),
        "content": "test content",
        "chunk_index": 0,
        "total_chunks": 1,
        "content_hash": "a" * 64,
        "embedding_status": EmbeddingStatus.completed,
        "enrichment_status": EnrichmentStatus.pending,
        "created_at": datetime.now(UTC),
        "embedding": vec.tolist(),
        "embedding_model": "test-model",
        "collection": "default",
    }
    defaults.update(overrides)
    return EmbeddedChunk(**defaults)  # type: ignore[arg-type]


@pytest.fixture()
def mock_inner_store() -> AsyncMock:
    store = AsyncMock()
    store.upsert = AsyncMock()
    store.search = AsyncMock(return_value=[])
    store.create_collection = AsyncMock()
    store.collection_exists = AsyncMock(return_value=True)
    store.delete_by_ids = AsyncMock()
    store.delete_collection = AsyncMock()
    return store


@pytest.fixture()
def wrapper(mock_inner_store: AsyncMock) -> QuantizedVectorStoreWrapper:
    return QuantizedVectorStoreWrapper(
        inner=mock_inner_store,
        dimension=64,
        bits=4,
        seed=42,
    )


class TestQuantizedUpsert:
    @pytest.mark.asyncio
    async def test_upsert_calls_inner_with_dequantized(
        self,
        wrapper: QuantizedVectorStoreWrapper,
        mock_inner_store: AsyncMock,
    ) -> None:
        rng = np.random.default_rng(0)
        chunk = _make_embedded_chunk(64, rng)

        await wrapper.upsert([chunk], "test_collection")

        mock_inner_store.upsert.assert_called_once()
        passed_chunks = mock_inner_store.upsert.call_args[0][0]
        assert len(passed_chunks) == 1
        # The embedding should be different after quantize-dequantize lossy round-trip
        assert passed_chunks[0].embedding != chunk.embedding

    @pytest.mark.asyncio
    async def test_upsert_preserves_chunk_metadata(
        self,
        wrapper: QuantizedVectorStoreWrapper,
        mock_inner_store: AsyncMock,
    ) -> None:
        rng = np.random.default_rng(1)
        doc_id = uuid.uuid4()
        chunk = _make_embedded_chunk(64, rng, document_id=doc_id, content="hello world")

        await wrapper.upsert([chunk], "test_collection")

        passed_chunks = mock_inner_store.upsert.call_args[0][0]
        assert passed_chunks[0].document_id == doc_id
        assert passed_chunks[0].content == "hello world"
        assert passed_chunks[0].id == chunk.id

    @pytest.mark.asyncio
    async def test_upsert_empty_list_delegates(
        self,
        wrapper: QuantizedVectorStoreWrapper,
        mock_inner_store: AsyncMock,
    ) -> None:
        await wrapper.upsert([], "test_collection")
        mock_inner_store.upsert.assert_called_once_with([], "test_collection")

    @pytest.mark.asyncio
    async def test_upsert_multiple_chunks(
        self,
        wrapper: QuantizedVectorStoreWrapper,
        mock_inner_store: AsyncMock,
    ) -> None:
        rng = np.random.default_rng(2)
        chunks = [_make_embedded_chunk(64, rng, chunk_index=i) for i in range(5)]

        await wrapper.upsert(chunks, "test_collection")

        passed_chunks = mock_inner_store.upsert.call_args[0][0]
        assert len(passed_chunks) == 5

    @pytest.mark.asyncio
    async def test_upsert_preserves_embedding_length(
        self,
        wrapper: QuantizedVectorStoreWrapper,
        mock_inner_store: AsyncMock,
    ) -> None:
        rng = np.random.default_rng(3)
        chunk = _make_embedded_chunk(64, rng)

        await wrapper.upsert([chunk], "col")

        passed_chunks = mock_inner_store.upsert.call_args[0][0]
        assert len(passed_chunks[0].embedding) == 64


class TestQuantizedSearch:
    @pytest.mark.asyncio
    async def test_search_delegates(
        self,
        wrapper: QuantizedVectorStoreWrapper,
        mock_inner_store: AsyncMock,
    ) -> None:
        await wrapper.search([0.1] * 64, "col", top_k=5)
        mock_inner_store.search.assert_called_once()

    @pytest.mark.asyncio
    async def test_search_passes_all_args(
        self,
        wrapper: QuantizedVectorStoreWrapper,
        mock_inner_store: AsyncMock,
    ) -> None:
        filters = {"collection": "test"}
        await wrapper.search(
            [0.1] * 64, "col", top_k=10, filters=filters, score_threshold=0.5
        )
        mock_inner_store.search.assert_called_once_with(
            [0.1] * 64, "col", 10, filters, 0.5
        )

    @pytest.mark.asyncio
    async def test_search_returns_inner_results(
        self,
        wrapper: QuantizedVectorStoreWrapper,
        mock_inner_store: AsyncMock,
    ) -> None:
        expected = [{"chunk_id": "abc", "score": 0.9}]
        mock_inner_store.search.return_value = expected

        result = await wrapper.search([0.1] * 64, "col")
        assert result == expected


class TestDelegatedMethods:
    @pytest.mark.asyncio
    async def test_delete_by_ids_delegates(
        self,
        wrapper: QuantizedVectorStoreWrapper,
        mock_inner_store: AsyncMock,
    ) -> None:
        ids = [uuid.uuid4(), uuid.uuid4()]
        await wrapper.delete_by_ids(ids, "col")
        mock_inner_store.delete_by_ids.assert_called_once_with(ids, "col")

    @pytest.mark.asyncio
    async def test_delete_collection_delegates(
        self,
        wrapper: QuantizedVectorStoreWrapper,
        mock_inner_store: AsyncMock,
    ) -> None:
        await wrapper.delete_collection("col")
        mock_inner_store.delete_collection.assert_called_once_with("col")

    @pytest.mark.asyncio
    async def test_create_collection_delegates(
        self,
        wrapper: QuantizedVectorStoreWrapper,
        mock_inner_store: AsyncMock,
    ) -> None:
        await wrapper.create_collection("col", 64)
        mock_inner_store.create_collection.assert_called_once_with("col", 64)

    @pytest.mark.asyncio
    async def test_collection_exists_delegates(
        self,
        wrapper: QuantizedVectorStoreWrapper,
        mock_inner_store: AsyncMock,
    ) -> None:
        result = await wrapper.collection_exists("col")
        assert result is True
        mock_inner_store.collection_exists.assert_called_once_with("col")
