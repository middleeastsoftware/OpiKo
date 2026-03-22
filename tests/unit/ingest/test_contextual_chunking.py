"""Tests for contextual chunking — header prepend with hash recalculation."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from opiko.ingest.chunking.chonkie_adapter import ChonkieChunker
from opiko.ingest.models import Chunk, ChunkingConfig, Document
from opiko.ingest.db.pg_models import FileType


def _make_document(source: str = "/data/report.pdf", content: str = "Hello world. Foo bar.") -> Document:
    return Document(
        id=uuid.uuid4(),
        source=source,
        content=content,
        file_type=FileType.pdf,
        content_hash=hashlib.sha256(content.encode()).hexdigest(),
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


def _make_chunk(content: str, index: int = 0, doc_id: uuid.UUID | None = None) -> Chunk:
    return Chunk(
        id=uuid.uuid4(),
        document_id=doc_id or uuid.uuid4(),
        content=content,
        chunk_index=index,
        total_chunks=1,
        content_hash=hashlib.sha256(content.encode()).hexdigest(),
        created_at=datetime.now(UTC),
    )


class _FakeRawChunk:
    def __init__(self, text: str) -> None:
        self.text = text


@pytest.fixture
def contextual_config() -> ChunkingConfig:
    return ChunkingConfig(
        strategy="recursive",
        chunk_size=512,
        chunk_overlap=50,
        contextual_enabled=True,
        context_mode="header",
    )


@pytest.fixture
def disabled_config() -> ChunkingConfig:
    return ChunkingConfig(
        strategy="recursive",
        chunk_size=512,
        chunk_overlap=50,
        contextual_enabled=False,
    )


class TestContextualChunking:
    """Verify contextual chunking prepends document context."""

    @patch("opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker")
    async def test_header_prepend(
        self, mock_create: MagicMock, contextual_config: ChunkingConfig
    ) -> None:
        """Chunks should have 'Document: <stem>\\n\\n' prepended."""
        fake_chunker = MagicMock()
        fake_chunker.chunk.return_value = [
            _FakeRawChunk("First chunk text."),
            _FakeRawChunk("Second chunk text."),
        ]
        mock_create.return_value = fake_chunker

        chunker = ChonkieChunker(contextual_config)
        doc = _make_document(source="/data/quarterly_report.pdf")
        result = await chunker.chunk(doc)

        assert len(result) == 2
        for chunk in result:
            assert chunk.content.startswith("Document: quarterly_report\n\n")

        assert "First chunk text." in result[0].content
        assert "Second chunk text." in result[1].content

    @patch("opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker")
    async def test_hash_recalculated(
        self, mock_create: MagicMock, contextual_config: ChunkingConfig
    ) -> None:
        """Content hash must be recalculated for the prefixed content."""
        fake_chunker = MagicMock()
        raw_text = "Some text content."
        fake_chunker.chunk.return_value = [_FakeRawChunk(raw_text)]
        mock_create.return_value = fake_chunker

        chunker = ChonkieChunker(contextual_config)
        doc = _make_document(source="/docs/my_file.txt")
        result = await chunker.chunk(doc)

        expected_content = f"Document: my_file\n\n{raw_text}"
        expected_hash = hashlib.sha256(expected_content.encode("utf-8")).hexdigest()

        assert result[0].content == expected_content
        assert result[0].content_hash == expected_hash
        # Hash should NOT be the hash of the raw text alone
        raw_hash = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
        assert result[0].content_hash != raw_hash

    @patch("opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker")
    async def test_disabled_passthrough(
        self, mock_create: MagicMock, disabled_config: ChunkingConfig
    ) -> None:
        """When contextual_enabled=False, chunks are unchanged."""
        raw_text = "Plain chunk."
        fake_chunker = MagicMock()
        fake_chunker.chunk.return_value = [_FakeRawChunk(raw_text)]
        mock_create.return_value = fake_chunker

        chunker = ChonkieChunker(disabled_config)
        doc = _make_document(source="/data/test.pdf")
        result = await chunker.chunk(doc)

        assert len(result) == 1
        assert result[0].content == raw_text
        assert not result[0].content.startswith("Document:")

    @patch("opiko.ingest.chunking.chonkie_adapter.ChonkieChunker._create_chunker")
    async def test_unknown_source_uses_unknown(
        self, mock_create: MagicMock, contextual_config: ChunkingConfig
    ) -> None:
        """When source is empty, falls back to 'Unknown'."""
        fake_chunker = MagicMock()
        fake_chunker.chunk.return_value = [_FakeRawChunk("text")]
        mock_create.return_value = fake_chunker

        chunker = ChonkieChunker(contextual_config)
        doc = _make_document(source="", content="text")
        result = await chunker.chunk(doc)

        assert result[0].content.startswith("Document: Unknown\n\n")
