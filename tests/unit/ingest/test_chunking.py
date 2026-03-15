"""Tests for document chunking."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

from opiko.ingest.chunking.chonkie_adapter import ChonkieChunker
from opiko.ingest.chunking.factory import get_chunker
from opiko.ingest.db.pg_models import FileType
from opiko.ingest.models import ChunkingConfig, Document
from opiko.shared.exceptions import ChunkerError


def _make_document(content: str = "Some test content") -> Document:
    now = datetime.now(UTC)
    return Document(
        id=uuid.uuid4(),
        source="test.md",
        content=content,
        file_type=FileType.markdown,
        content_hash="a" * 64,
        created_at=now,
        updated_at=now,
    )


def _mock_chonkie_chunk(text: str) -> MagicMock:
    chunk = MagicMock()
    chunk.text = text
    return chunk


class TestChonkieChunker:
    def test_unknown_strategy_raises(self) -> None:
        config = ChunkingConfig(strategy="unknown", chunk_size=100, chunk_overlap=10)
        with pytest.raises(ChunkerError, match="Unknown chunking strategy"):
            ChonkieChunker(config)

    @pytest.mark.asyncio
    async def test_chunk_returns_chunks(self) -> None:
        mock_chunker = MagicMock()
        mock_chunker.chunk.return_value = [
            _mock_chonkie_chunk("First chunk"),
            _mock_chonkie_chunk("Second chunk"),
        ]

        config = ChunkingConfig(strategy="recursive", chunk_size=100, chunk_overlap=10)
        with patch(
            "opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker",
            return_value=mock_chunker,
        ):
            chunker = ChonkieChunker(config)
            doc = _make_document("First chunk Second chunk")
            chunks = await chunker.chunk(doc)

        assert len(chunks) == 2
        assert chunks[0].content == "First chunk"
        assert chunks[1].content == "Second chunk"

    @pytest.mark.asyncio
    async def test_chunk_index_and_total(self) -> None:
        mock_chunker = MagicMock()
        mock_chunker.chunk.return_value = [
            _mock_chonkie_chunk("A"),
            _mock_chonkie_chunk("B"),
            _mock_chonkie_chunk("C"),
        ]

        config = ChunkingConfig(strategy="recursive", chunk_size=100, chunk_overlap=10)
        with patch(
            "opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker",
            return_value=mock_chunker,
        ):
            chunker = ChonkieChunker(config)
            chunks = await chunker.chunk(_make_document())

        assert [c.chunk_index for c in chunks] == [0, 1, 2]
        assert all(c.total_chunks == 3 for c in chunks)

    @pytest.mark.asyncio
    async def test_document_id_propagated(self) -> None:
        mock_chunker = MagicMock()
        mock_chunker.chunk.return_value = [_mock_chonkie_chunk("text")]

        config = ChunkingConfig(strategy="recursive", chunk_size=100, chunk_overlap=10)
        doc = _make_document()
        with patch(
            "opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker",
            return_value=mock_chunker,
        ):
            chunker = ChonkieChunker(config)
            chunks = await chunker.chunk(doc)

        assert chunks[0].document_id == doc.id

    @pytest.mark.asyncio
    async def test_content_hash_computed(self) -> None:
        mock_chunker = MagicMock()
        mock_chunker.chunk.return_value = [_mock_chonkie_chunk("hello")]

        config = ChunkingConfig(strategy="recursive", chunk_size=100, chunk_overlap=10)
        with patch(
            "opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker",
            return_value=mock_chunker,
        ):
            chunker = ChonkieChunker(config)
            chunks = await chunker.chunk(_make_document())

        assert len(chunks[0].content_hash) == 64

    @pytest.mark.asyncio
    async def test_empty_document(self) -> None:
        mock_chunker = MagicMock()
        mock_chunker.chunk.return_value = []

        config = ChunkingConfig(strategy="recursive", chunk_size=100, chunk_overlap=10)
        with patch(
            "opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker",
            return_value=mock_chunker,
        ):
            chunker = ChonkieChunker(config)
            chunks = await chunker.chunk(_make_document(""))

        assert chunks == []


class TestGetChunker:
    def test_returns_chonkie_chunker(self) -> None:
        config = ChunkingConfig(
            strategy="recursive",
            chunk_size=200,
            chunk_overlap=20,
        )
        with patch(
            "opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker",
        ):
            chunker = get_chunker(config)
        assert isinstance(chunker, ChonkieChunker)

    def test_uses_settings_defaults(self) -> None:
        with patch(
            "opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker",
        ):
            chunker = get_chunker()
        assert isinstance(chunker, ChonkieChunker)
