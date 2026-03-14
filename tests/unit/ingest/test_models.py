"""Tests for ingest Pydantic domain models."""

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from opiko.ingest.db.pg_models import (
    DocumentStatus,
    EmbeddingStatus,
    EnrichmentStatus,
    ErrorStep,
    FileType,
    JobStatus,
)
from opiko.ingest.models import (
    Chunk,
    ChunkingConfig,
    Document,
    EmbeddedChunk,
    EnrichmentConfig,
    IngestError,
    IngestJob,
    IngestReport,
    SourceConfig,
    SourceProfile,
)

# -- Document --


def test_document_construction() -> None:
    doc = Document(
        id=uuid.uuid4(),
        source="/data/test.pdf",
        content="hello world",
        file_type=FileType.pdf,
        content_hash="a" * 64,
        metadata={},
        status=DocumentStatus.pending,
        total_chunks=None,
        profile=None,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    assert doc.source == "/data/test.pdf"
    assert doc.file_type == FileType.pdf


def test_document_is_frozen() -> None:
    doc = Document(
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
    with pytest.raises(ValidationError):
        doc.source = "changed"  # type: ignore[misc]


def test_document_model_copy() -> None:
    doc = Document(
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
    updated = doc.model_copy(update={"status": DocumentStatus.completed})
    assert updated.status == DocumentStatus.completed
    assert doc.status == DocumentStatus.pending  # original unchanged


def test_document_metadata_default() -> None:
    doc = Document(
        id=uuid.uuid4(),
        source="/data/test.pdf",
        content="",
        file_type=FileType.txt,
        content_hash="b" * 64,
        status=DocumentStatus.pending,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    assert doc.metadata == {}


# -- Chunk --


def test_chunk_construction() -> None:
    chunk = Chunk(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        content="chunk text",
        chunk_index=0,
        total_chunks=5,
        content_hash="c" * 64,
        embedding_status=EmbeddingStatus.pending,
        enrichment_status=EnrichmentStatus.pending,
        created_at=datetime.now(UTC),
    )
    assert chunk.chunk_index == 0
    assert chunk.section_title is None
    assert chunk.page_number is None
    assert chunk.parent_id is None


def test_chunk_index_non_negative() -> None:
    with pytest.raises(ValidationError):
        Chunk(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            content="text",
            chunk_index=-1,
            total_chunks=1,
            content_hash="c" * 64,
            embedding_status=EmbeddingStatus.pending,
            enrichment_status=EnrichmentStatus.pending,
            created_at=datetime.now(UTC),
        )


# -- EmbeddedChunk --


def test_embedded_chunk_extends_chunk() -> None:
    ec = EmbeddedChunk(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        content="text",
        chunk_index=0,
        total_chunks=1,
        content_hash="d" * 64,
        embedding_status=EmbeddingStatus.completed,
        enrichment_status=EnrichmentStatus.pending,
        created_at=datetime.now(UTC),
        embedding=[0.1, 0.2, 0.3],
        embedding_model="text-embedding-3-small",
    )
    assert len(ec.embedding) == 3
    assert ec.embedding_model == "text-embedding-3-small"
    assert isinstance(ec, Chunk)


# -- IngestJob --


def test_ingest_job_defaults() -> None:
    job = IngestJob(
        id=uuid.uuid4(),
        status=JobStatus.running,
        total_docs=0,
        succeeded=0,
        failed=0,
        skipped=0,
        started_at=datetime.now(UTC),
    )
    assert job.profile is None
    assert job.completed_at is None
    assert job.duration_seconds is None


# -- IngestError --


def test_ingest_error_construction() -> None:
    err = IngestError(
        id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        error_type="ValueError",
        message="bad input",
        step=ErrorStep.loading,
        created_at=datetime.now(UTC),
    )
    assert err.document_id is None
    assert err.traceback is None


# -- IngestReport --


def test_ingest_report() -> None:
    job = IngestJob(
        id=uuid.uuid4(),
        status=JobStatus.completed,
        total_docs=10,
        succeeded=8,
        failed=2,
        skipped=0,
        started_at=datetime.now(UTC),
    )
    err = IngestError(
        id=uuid.uuid4(),
        job_id=job.id,
        error_type="IOError",
        message="file not found",
        step=ErrorStep.loading,
        created_at=datetime.now(UTC),
    )
    report = IngestReport(job=job, errors=[err])
    assert len(report.errors) == 1


# -- SourceProfile --


def test_source_profile() -> None:
    profile = SourceProfile(
        name="legal_docs",
        description="Legal documents",
        chunking=ChunkingConfig(
            strategy="semantic", chunk_size=1024, chunk_overlap=128
        ),
        enrichment=EnrichmentConfig(
            summary_enabled=True,
            entities_enabled=True,
            keywords_enabled=False,
        ),
        sources=[
            SourceConfig(type="local", path="./data/legal/"),
        ],
    )
    assert profile.chunking.chunk_size == 1024
    assert profile.sources[0].type == "local"


def test_chunking_config_overlap_less_than_size() -> None:
    with pytest.raises(ValidationError):
        ChunkingConfig(strategy="recursive", chunk_size=100, chunk_overlap=100)


def test_serialization_roundtrip() -> None:
    doc = Document(
        id=uuid.uuid4(),
        source="/data/test.pdf",
        content="text",
        file_type=FileType.pdf,
        content_hash="e" * 64,
        metadata={"key": "value"},
        status=DocumentStatus.pending,
        total_chunks=None,
        profile=None,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    data = doc.model_dump(mode="json")
    restored = Document.model_validate(data)
    assert restored == doc
