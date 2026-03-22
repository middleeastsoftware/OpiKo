"""Tests for parent-child chunking in ChonkieChunker."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

from opiko.ingest.chunking.chonkie_adapter import ChonkieChunker
from opiko.ingest.chunking.factory import get_chunker
from opiko.ingest.db.pg_models import FileType
from opiko.ingest.models import ChunkingConfig, Document
from opiko.shared.config import OpiKoSettings


def _make_document(content: str = "A" * 4096) -> Document:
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


class TestParentChildChunking:
    """Tests for two-pass parent-child chunking."""

    @pytest.mark.asyncio
    async def test_disabled_uses_normal_chunking(self) -> None:
        """When parent_child_enabled is False, normal chunking applies."""
        mock_chunker = MagicMock()
        mock_chunker.chunk.return_value = [
            _mock_chonkie_chunk("chunk1"),
            _mock_chonkie_chunk("chunk2"),
        ]

        config = ChunkingConfig(
            strategy="recursive",
            chunk_size=512,
            chunk_overlap=50,
            parent_child_enabled=False,
        )
        with patch(
            "opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker",
            return_value=mock_chunker,
        ):
            chunker = ChonkieChunker(config)
            chunks = await chunker.chunk(_make_document("chunk1 chunk2"))

        assert len(chunks) == 2
        # No parent chunks in normal mode
        assert all(c.parent_id is None for c in chunks)

    @pytest.mark.asyncio
    async def test_parent_child_creates_parents_and_children(self) -> None:
        """Two-pass chunking creates parent chunks and child chunks."""
        parent_texts = ["Parent content block one.", "Parent content block two."]
        child_texts_1 = ["Child 1A", "Child 1B"]
        child_texts_2 = ["Child 2A"]

        def mock_create_chunker(config: ChunkingConfig) -> MagicMock:
            mock = MagicMock()
            if config.chunk_size == 2048:
                # Parent chunker
                mock.chunk.return_value = [
                    _mock_chonkie_chunk(t) for t in parent_texts
                ]
            elif config.chunk_size == 256:
                # Child chunker — returns children per parent content
                def chunk_children(text: str) -> list[MagicMock]:
                    if text == parent_texts[0]:
                        return [_mock_chonkie_chunk(t) for t in child_texts_1]
                    return [_mock_chonkie_chunk(t) for t in child_texts_2]

                mock.chunk.side_effect = chunk_children
            return mock

        config = ChunkingConfig(
            strategy="recursive",
            chunk_size=512,
            chunk_overlap=50,
            parent_child_enabled=True,
            parent_size=2048,
            child_size=256,
        )
        with patch(
            "opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker",
            side_effect=mock_create_chunker,
        ):
            chunker = ChonkieChunker(config)
            doc = _make_document()
            chunks = await chunker.chunk(doc)

        # 2 parents + 2 children from parent1 + 1 child from parent2 = 5
        assert len(chunks) == 5

        # First chunk is parent (no parent_id)
        assert chunks[0].parent_id is None
        assert chunks[0].content == "Parent content block one."

        # Children of first parent
        parent1_id = chunks[0].id
        assert chunks[1].parent_id == parent1_id
        assert chunks[1].content == "Child 1A"

        assert chunks[2].parent_id == parent1_id
        assert chunks[2].content == "Child 1B"

        # Second parent (no parent_id)
        assert chunks[3].parent_id is None
        assert chunks[3].content == "Parent content block two."

        # Child of second parent
        parent2_id = chunks[3].id
        assert chunks[4].parent_id == parent2_id
        assert chunks[4].content == "Child 2A"

    @pytest.mark.asyncio
    async def test_parent_child_chunk_indices_sequential(self) -> None:
        """Chunk indices are globally sequential across parents and children."""

        def mock_create_chunker(config: ChunkingConfig) -> MagicMock:
            mock = MagicMock()
            if config.chunk_size == 2048:
                mock.chunk.return_value = [
                    _mock_chonkie_chunk("P1"),
                    _mock_chonkie_chunk("P2"),
                ]
            else:
                mock.chunk.return_value = [_mock_chonkie_chunk("C")]
            return mock

        config = ChunkingConfig(
            strategy="recursive",
            chunk_size=512,
            chunk_overlap=50,
            parent_child_enabled=True,
            parent_size=2048,
            child_size=256,
        )
        with patch(
            "opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker",
            side_effect=mock_create_chunker,
        ):
            chunker = ChonkieChunker(config)
            chunks = await chunker.chunk(_make_document())

        # 2 parents + 1 child each = 4 chunks, indices 0-3
        indices = [c.chunk_index for c in chunks]
        assert indices == [0, 1, 2, 3]

    @pytest.mark.asyncio
    async def test_parent_child_total_chunks_correct(self) -> None:
        """All chunks have the correct total_chunks count."""

        def mock_create_chunker(config: ChunkingConfig) -> MagicMock:
            mock = MagicMock()
            if config.chunk_size == 2048:
                mock.chunk.return_value = [_mock_chonkie_chunk("P1")]
            else:
                mock.chunk.return_value = [
                    _mock_chonkie_chunk("C1"),
                    _mock_chonkie_chunk("C2"),
                ]
            return mock

        config = ChunkingConfig(
            strategy="recursive",
            chunk_size=512,
            chunk_overlap=50,
            parent_child_enabled=True,
            parent_size=2048,
            child_size=256,
        )
        with patch(
            "opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker",
            side_effect=mock_create_chunker,
        ):
            chunker = ChonkieChunker(config)
            chunks = await chunker.chunk(_make_document())

        # 1 parent + 2 children = 3
        assert len(chunks) == 3
        assert all(c.total_chunks == 3 for c in chunks)

    @pytest.mark.asyncio
    async def test_parent_child_document_id_propagated(self) -> None:
        """All chunks reference the correct document_id."""

        def mock_create_chunker(config: ChunkingConfig) -> MagicMock:
            mock = MagicMock()
            if config.chunk_size == 2048:
                mock.chunk.return_value = [_mock_chonkie_chunk("P")]
            else:
                mock.chunk.return_value = [_mock_chonkie_chunk("C")]
            return mock

        config = ChunkingConfig(
            strategy="recursive",
            chunk_size=512,
            chunk_overlap=50,
            parent_child_enabled=True,
            parent_size=2048,
            child_size=256,
        )
        doc = _make_document()
        with patch(
            "opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker",
            side_effect=mock_create_chunker,
        ):
            chunker = ChonkieChunker(config)
            chunks = await chunker.chunk(doc)

        assert all(c.document_id == doc.id for c in chunks)

    @pytest.mark.asyncio
    async def test_parent_child_content_hashes(self) -> None:
        """Each chunk gets a unique SHA-256 content hash."""

        def mock_create_chunker(config: ChunkingConfig) -> MagicMock:
            mock = MagicMock()
            if config.chunk_size == 2048:
                mock.chunk.return_value = [_mock_chonkie_chunk("Parent")]
            else:
                mock.chunk.return_value = [_mock_chonkie_chunk("Child")]
            return mock

        config = ChunkingConfig(
            strategy="recursive",
            chunk_size=512,
            chunk_overlap=50,
            parent_child_enabled=True,
            parent_size=2048,
            child_size=256,
        )
        with patch(
            "opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker",
            side_effect=mock_create_chunker,
        ):
            chunker = ChonkieChunker(config)
            chunks = await chunker.chunk(_make_document())

        # All hashes are 64 chars
        assert all(len(c.content_hash) == 64 for c in chunks)

    @pytest.mark.asyncio
    async def test_empty_document_parent_child(self) -> None:
        """Empty document produces no chunks in parent-child mode."""

        def mock_create_chunker(config: ChunkingConfig) -> MagicMock:
            mock = MagicMock()
            mock.chunk.return_value = []
            return mock

        config = ChunkingConfig(
            strategy="recursive",
            chunk_size=512,
            chunk_overlap=50,
            parent_child_enabled=True,
            parent_size=2048,
            child_size=256,
        )
        with patch(
            "opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker",
            side_effect=mock_create_chunker,
        ):
            chunker = ChonkieChunker(config)
            chunks = await chunker.chunk(_make_document(""))

        assert chunks == []


class TestChunkingConfigParentChild:
    """Tests for parent-child fields on ChunkingConfig."""

    def test_defaults(self) -> None:
        config = ChunkingConfig(strategy="recursive", chunk_size=100, chunk_overlap=10)
        assert config.parent_child_enabled is False
        assert config.parent_size == 2048
        assert config.child_size == 256

    def test_custom_values(self) -> None:
        config = ChunkingConfig(
            strategy="recursive",
            chunk_size=100,
            chunk_overlap=10,
            parent_child_enabled=True,
            parent_size=4096,
            child_size=128,
        )
        assert config.parent_child_enabled is True
        assert config.parent_size == 4096
        assert config.child_size == 128


class TestGetChunkerWithParentChild:
    """Tests for factory integration with parent-child settings."""

    def test_factory_passes_parent_child_settings(self) -> None:
        settings = OpiKoSettings(
            chunking_parent_child_enabled=True,
            chunking_parent_size=4096,
            chunking_child_size=128,
        )
        with patch(
            "opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker",
        ):
            chunker = get_chunker(settings=settings)

        assert isinstance(chunker, ChonkieChunker)
        assert chunker._config.parent_child_enabled is True
        assert chunker._config.parent_size == 4096
        assert chunker._config.child_size == 128

    def test_factory_defaults_disabled(self) -> None:
        with patch(
            "opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker",
        ):
            chunker = get_chunker()

        assert isinstance(chunker, ChonkieChunker)
        assert chunker._config.parent_child_enabled is False
