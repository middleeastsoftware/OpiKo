"""Pydantic v2 domain models for the ingest module."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from opiko.ingest.db.pg_models import (
    DocumentStatus,
    EmbeddingStatus,
    EnrichmentStatus,
    ErrorStep,
    FileType,
    JobStatus,
    SourceType,
)


class Document(BaseModel):
    """A source document in the ingest pipeline."""

    model_config = ConfigDict(frozen=True)

    id: uuid.UUID
    source: str
    content: str
    file_type: FileType
    content_hash: str = Field(min_length=64, max_length=64)
    metadata: dict[str, Any] = Field(default_factory=dict)
    status: DocumentStatus = DocumentStatus.pending
    total_chunks: int | None = None
    collection: str = "default"
    profile: str | None = None
    source_type: SourceType | None = None
    original_filename: str | None = None
    file_size_bytes: int | None = None
    s3_key: str | None = None
    raw_bytes: bytes | None = Field(default=None, exclude=True)
    created_at: datetime
    updated_at: datetime


class Chunk(BaseModel):
    """A text chunk derived from a document."""

    model_config = ConfigDict(frozen=True)

    id: uuid.UUID
    document_id: uuid.UUID
    content: str
    chunk_index: int = Field(ge=0)
    total_chunks: int = Field(ge=0)
    content_hash: str = Field(min_length=64, max_length=64)
    section_title: str | None = None
    page_number: int | None = None
    parent_id: uuid.UUID | None = None
    embedding_status: EmbeddingStatus = EmbeddingStatus.pending
    enrichment_status: EnrichmentStatus = EnrichmentStatus.pending
    created_at: datetime


class EmbeddedChunk(Chunk):
    """A chunk with its embedding vector."""

    embedding: list[float]
    embedding_model: str
    collection: str = "default"


class EnrichmentResult(BaseModel):
    """Result of enriching a single chunk."""

    model_config = ConfigDict(frozen=True)

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    summary: str | None = None
    entities: list[str] | None = None
    keywords: list[str] | None = None
    enrichment_versions: dict[str, dict[str, str]] = Field(
        default_factory=dict,
    )


class IngestJob(BaseModel):
    """Tracks a batch ingest pipeline run."""

    model_config = ConfigDict(frozen=True)

    id: uuid.UUID
    status: JobStatus = JobStatus.running
    collection: str | None = None
    profile: str | None = None
    total_docs: int = Field(ge=0, default=0)
    succeeded: int = Field(ge=0, default=0)
    failed: int = Field(ge=0, default=0)
    skipped: int = Field(ge=0, default=0)
    started_at: datetime
    completed_at: datetime | None = None
    duration_seconds: float | None = None


class IngestError(BaseModel):
    """An error recorded during an ingest pipeline run."""

    model_config = ConfigDict(frozen=True)

    id: uuid.UUID
    job_id: uuid.UUID
    document_id: uuid.UUID | None = None
    error_type: str
    message: str
    traceback: str | None = None
    step: ErrorStep
    created_at: datetime


class IngestReport(BaseModel):
    """Summary of an ingest job with its errors."""

    model_config = ConfigDict(frozen=True)

    job: IngestJob
    errors: list[IngestError]


# -- Source profile config models --


class CleaningConfig(BaseModel):
    """Cleaning strategy configuration."""

    model_config = ConfigDict(frozen=True)

    strategy: str = "whitespace_normalizer"

    # HtmlStripper options
    preserve_links: bool = False
    preserve_tables: bool = False

    # WhitespaceNormalizer options
    collapse_newlines: bool = True
    trim: bool = True

    # HeaderFooterRemover options
    header_lines: int = Field(ge=0, default=0)
    footer_lines: int = Field(ge=0, default=0)


class ChunkingConfig(BaseModel):
    """Chunking strategy configuration."""

    model_config = ConfigDict(frozen=True)

    strategy: str = "semantic"
    chunk_size: int = Field(gt=0, default=512)
    chunk_overlap: int = Field(ge=0, default=50)
    parent_child_enabled: bool = False
    parent_size: int = Field(gt=0, default=2048)
    child_size: int = Field(gt=0, default=256)
    contextual_enabled: bool = False
    context_mode: str = "header"

    @model_validator(mode="after")
    def _validate_sizes(self) -> ChunkingConfig:
        if self.chunk_overlap >= self.chunk_size:
            msg = "chunk_overlap must be less than chunk_size"
            raise ValueError(msg)
        if self.parent_child_enabled and self.parent_size <= self.child_size:
            msg = (
                "parent_size must be greater than child_size "
                "when parent_child_enabled is True"
            )
            raise ValueError(msg)
        return self


class EnrichmentConfig(BaseModel):
    """Enrichment toggles."""

    model_config = ConfigDict(frozen=True)

    summary_enabled: bool = False
    entities_enabled: bool = False
    keywords_enabled: bool = False


class SourceConfig(BaseModel):
    """A single source location."""

    model_config = ConfigDict(frozen=True)

    type: str
    path: str | None = None
    bucket: str | None = None
    prefix: str | None = None


class SourceProfile(BaseModel):
    """Named source profile loaded from YAML."""

    model_config = ConfigDict(frozen=True)

    name: str
    description: str = ""
    cleaning: CleaningConfig | None = None
    chunking: ChunkingConfig = Field(default_factory=ChunkingConfig)
    enrichment: EnrichmentConfig = Field(default_factory=EnrichmentConfig)
    sources: list[SourceConfig] = Field(default_factory=list)


__all__ = [
    "Chunk",
    "ChunkingConfig",
    "CleaningConfig",
    "Document",
    "DocumentStatus",
    "EmbeddedChunk",
    "EmbeddingStatus",
    "EnrichmentConfig",
    "EnrichmentResult",
    "EnrichmentStatus",
    "ErrorStep",
    "FileType",
    "IngestError",
    "IngestJob",
    "IngestReport",
    "JobStatus",
    "SourceConfig",
    "SourceProfile",
    "SourceType",
]
