"""Tests for EmbedJob background worker."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, PropertyMock

import pytest
from tenacity import wait_none

from opiko.ingest.db.pg_models import EmbeddingStatus
from opiko.ingest.jobs.embed_job import EmbedJob
from opiko.ingest.models import Chunk
from opiko.shared.config import OpiKoSettings, qdrant_collection_name


def _make_chunk(idx: int = 0) -> Chunk:
    return Chunk(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        content=f"chunk content {idx}",
        chunk_index=idx,
        total_chunks=1,
        content_hash="c" * 64,
        created_at=datetime.now(UTC),
    )


def _make_settings() -> OpiKoSettings:
    return OpiKoSettings(
        embedding_batch_size=10,
        pg_password="test",
    )


def _make_embedder(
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
    return embedder


class TestCollectionName:
    def test_simple(self) -> None:
        assert qdrant_collection_name("my-model") == "opiko_my-model"

    def test_slashes_replaced(self) -> None:
        assert qdrant_collection_name("org/model-v2") == "opiko_org_model-v2"

    def test_spaces_replaced(self) -> None:
        assert qdrant_collection_name("my model") == "opiko_my_model"


class TestEmbedJob:
    @pytest.mark.asyncio
    async def test_no_pending_returns_zero(self) -> None:
        embedder = _make_embedder()
        chunk_repo = AsyncMock()
        chunk_repo.get_pending_embedding = AsyncMock(
            return_value=[],
        )
        vector_store = AsyncMock()
        vector_store.collection_exists = AsyncMock(
            return_value=True,
        )

        job = EmbedJob(
            embedder,
            chunk_repo,
            vector_store,
            _make_settings(),
        )
        result = await job.run()

        assert result == 0

    @pytest.mark.asyncio
    async def test_single_batch_success(self) -> None:
        chunks = [_make_chunk(0), _make_chunk(1)]
        embedder = _make_embedder()
        embedder.embed = AsyncMock(
            return_value=[[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]],
        )

        chunk_repo = AsyncMock()
        # First call returns chunks, second returns empty
        chunk_repo.get_pending_embedding = AsyncMock(
            side_effect=[chunks, []],
        )
        chunk_repo.update_embedding_status = AsyncMock()

        vector_store = AsyncMock()
        vector_store.collection_exists = AsyncMock(
            return_value=True,
        )
        vector_store.upsert = AsyncMock()

        job = EmbedJob(
            embedder,
            chunk_repo,
            vector_store,
            _make_settings(),
        )
        result = await job.run()

        assert result == 2
        vector_store.upsert.assert_awaited_once()
        # Should have been called with processing then completed
        assert chunk_repo.update_embedding_status.await_count == 2

    @pytest.mark.asyncio
    async def test_multi_batch_loop(self) -> None:
        batch1 = [_make_chunk(0)]
        batch2 = [_make_chunk(1)]

        embedder = _make_embedder()
        embedder.embed = AsyncMock(
            return_value=[[0.1, 0.2, 0.3]],
        )

        chunk_repo = AsyncMock()
        chunk_repo.get_pending_embedding = AsyncMock(
            side_effect=[batch1, batch2, []],
        )
        chunk_repo.update_embedding_status = AsyncMock()

        vector_store = AsyncMock()
        vector_store.collection_exists = AsyncMock(
            return_value=True,
        )
        vector_store.upsert = AsyncMock()

        job = EmbedJob(
            embedder,
            chunk_repo,
            vector_store,
            _make_settings(),
        )
        result = await job.run()

        assert result == 2
        assert vector_store.upsert.await_count == 2

    @pytest.mark.asyncio
    async def test_batch_failure_marks_failed(self) -> None:
        chunks = [_make_chunk(0)]
        embedder = _make_embedder()
        embedder.embed = AsyncMock(
            side_effect=RuntimeError("API error"),
        )

        chunk_repo = AsyncMock()
        chunk_repo.get_pending_embedding = AsyncMock(
            return_value=chunks,
        )
        chunk_repo.update_embedding_status = AsyncMock()

        vector_store = AsyncMock()
        vector_store.collection_exists = AsyncMock(
            return_value=True,
        )

        job = EmbedJob(
            embedder,
            chunk_repo,
            vector_store,
            _make_settings(),
        )

        with pytest.raises(RuntimeError, match="API error"):
            await job.run()

        # Should have marked processing then failed
        calls = chunk_repo.update_embedding_status.call_args_list
        assert calls[0].args[1] == EmbeddingStatus.processing
        assert calls[1].args[1] == EmbeddingStatus.failed

    @pytest.mark.asyncio
    async def test_collection_auto_creation(self) -> None:
        embedder = _make_embedder(dims=128)
        chunk_repo = AsyncMock()
        chunk_repo.get_pending_embedding = AsyncMock(
            return_value=[],
        )

        vector_store = AsyncMock()
        vector_store.collection_exists = AsyncMock(
            return_value=False,
        )
        vector_store.create_collection = AsyncMock()

        job = EmbedJob(
            embedder,
            chunk_repo,
            vector_store,
            _make_settings(),
        )
        await job.run()

        vector_store.create_collection.assert_awaited_once_with(
            "opiko_test-model",
            128,
        )

    @pytest.mark.asyncio
    async def test_model_switch_reset(self) -> None:
        embedder = _make_embedder()
        chunk_repo = AsyncMock()
        chunk_repo.reset_all_embedding_status = AsyncMock(
            return_value=5,
        )

        vector_store = AsyncMock()
        vector_store.delete_collection = AsyncMock()

        job = EmbedJob(
            embedder,
            chunk_repo,
            vector_store,
            _make_settings(),
        )
        await job.reset_for_model_switch("old-model")

        vector_store.delete_collection.assert_awaited_once_with(
            "opiko_old-model",
        )
        chunk_repo.reset_all_embedding_status.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_process_batch_retries_on_transient_failure(
        self,
    ) -> None:
        """EmbedJob retries on transient errors, then succeeds."""
        chunks = [_make_chunk()]
        embedder = _make_embedder()
        # Fail twice, succeed on third attempt
        embedder.embed = AsyncMock(
            side_effect=[
                RuntimeError("rate limited"),
                RuntimeError("timeout"),
                [[0.1, 0.2, 0.3]],
            ],
        )

        chunk_repo = AsyncMock()
        chunk_repo.get_pending_embedding = AsyncMock(
            side_effect=[chunks, []],
        )
        chunk_repo.update_embedding_status = AsyncMock()

        vector_store = AsyncMock()
        vector_store.collection_exists = AsyncMock(
            return_value=True,
        )
        vector_store.upsert = AsyncMock()

        job = EmbedJob(
            embedder,
            chunk_repo,
            vector_store,
            _make_settings(),
        )
        job._embed_with_retry.retry.wait = wait_none()

        total = await job.run()

        assert total == 1
        assert embedder.embed.call_count == 3

    @pytest.mark.asyncio
    async def test_process_batch_raises_after_max_retries(
        self,
    ) -> None:
        """EmbedJob raises after exhausting retries."""
        chunks = [_make_chunk()]
        embedder = _make_embedder()
        embedder.embed = AsyncMock(
            side_effect=RuntimeError("always fails"),
        )

        chunk_repo = AsyncMock()
        chunk_repo.get_pending_embedding = AsyncMock(
            return_value=chunks,
        )
        chunk_repo.update_embedding_status = AsyncMock()

        vector_store = AsyncMock()
        vector_store.collection_exists = AsyncMock(
            return_value=True,
        )

        job = EmbedJob(
            embedder,
            chunk_repo,
            vector_store,
            _make_settings(),
        )
        job._embed_with_retry.retry.wait = wait_none()

        with pytest.raises(RuntimeError, match="always fails"):
            await job.run()

        # Should have tried 3 times
        assert embedder.embed.call_count == 3
