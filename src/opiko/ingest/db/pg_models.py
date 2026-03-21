"""SQLAlchemy 2.0 async ORM models for the ingest module."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any, ClassVar

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import Uuid as SAUuid
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
)
from sqlalchemy.sql import func

# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class DocumentStatus(enum.StrEnum):
    """Lifecycle status of a document in the ingest pipeline."""

    pending = "pending"
    loading = "loading"
    chunking = "chunking"
    enriching = "enriching"
    embedding = "embedding"
    storing = "storing"
    completed = "completed"
    failed = "failed"


class FileType(enum.StrEnum):
    """Supported file types for ingestion."""

    pdf = "pdf"
    docx = "docx"
    pptx = "pptx"
    xlsx = "xlsx"
    markdown = "markdown"
    txt = "txt"
    html = "html"
    url = "url"
    csv = "csv"


class EmbeddingStatus(enum.StrEnum):
    """Status of chunk embedding."""

    pending = "pending"
    processing = "processing"
    completed = "completed"
    failed = "failed"


class EnrichmentStatus(enum.StrEnum):
    """Status of chunk enrichment."""

    pending = "pending"
    processing = "processing"
    completed = "completed"
    failed = "failed"
    skipped = "skipped"


class JobStatus(enum.StrEnum):
    """Status of an ingest job."""

    queued = "queued"
    running = "running"
    completed = "completed"
    failed = "failed"
    partial = "partial"
    cancelled = "cancelled"


class SourceType(enum.StrEnum):
    """How the document was provided to the ingest pipeline."""

    path = "path"
    upload = "upload"
    url = "url"
    s3 = "s3"


class ErrorStep(enum.StrEnum):
    """Pipeline step where an error occurred."""

    loading = "loading"
    chunking = "chunking"
    enriching = "enriching"
    embedding = "embedding"
    storing = "storing"


# ---------------------------------------------------------------------------
# Base
# ---------------------------------------------------------------------------


class Base(DeclarativeBase):
    """Declarative base with shared type mappings."""

    type_annotation_map: ClassVar[dict[type, Any]] = {
        datetime: DateTime(timezone=True),
        DocumentStatus: Enum(
            DocumentStatus, name="document_status", native_enum=True
        ),
        FileType: Enum(FileType, name="file_type", native_enum=True),
        EmbeddingStatus: Enum(
            EmbeddingStatus, name="embedding_status", native_enum=True
        ),
        EnrichmentStatus: Enum(
            EnrichmentStatus, name="enrichment_status", native_enum=True
        ),
        JobStatus: Enum(JobStatus, name="job_status", native_enum=True),
        ErrorStep: Enum(ErrorStep, name="error_step", native_enum=True),
        SourceType: Enum(SourceType, name="source_type", native_enum=True),
    }


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class DocumentModel(Base):
    """Source document tracked through the ingest pipeline."""

    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid, primary_key=True, default=uuid.uuid4
    )
    source: Mapped[str] = mapped_column(String(1024), nullable=False)
    file_type: Mapped[FileType]
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[DocumentStatus] = mapped_column(
        default=DocumentStatus.pending
    )
    total_chunks: Mapped[int | None] = mapped_column(Integer, default=None)
    collection: Mapped[str] = mapped_column(
        String(100), nullable=False, server_default="default"
    )
    profile: Mapped[str | None] = mapped_column(String(100), default=None)
    source_type: Mapped[SourceType | None] = mapped_column(default=None)
    original_filename: Mapped[str | None] = mapped_column(
        String(512), default=None
    )
    file_size_bytes: Mapped[int | None] = mapped_column(
        BigInteger, default=None
    )
    s3_key: Mapped[str | None] = mapped_column(String(1024), default=None)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    chunks: Mapped[list[ChunkModel]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    errors: Mapped[list[IngestErrorModel]] = relationship(
        back_populates="document",
    )

    __table_args__ = (
        Index("ix_documents_content_hash", "content_hash"),
        Index("ix_documents_status", "status"),
        Index("ix_documents_source", "source"),
        Index("ix_documents_created_at", "created_at"),
        Index("ix_documents_collection", "collection"),
        Index("ix_documents_collection_status", "collection", "status"),
        Index("ix_documents_source_type", "source_type"),
    )


class ChunkModel(Base):
    """A text chunk derived from a document."""

    __tablename__ = "chunks"

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid, primary_key=True, default=uuid.uuid4
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    section_title: Mapped[str | None] = mapped_column(
        String(500), default=None
    )
    page_number: Mapped[int | None] = mapped_column(Integer, default=None)
    embedding_model: Mapped[str | None] = mapped_column(
        String(100), default=None
    )
    embedding_status: Mapped[EmbeddingStatus] = mapped_column(
        default=EmbeddingStatus.pending
    )
    enrichment_status: Mapped[EnrichmentStatus] = mapped_column(
        default=EnrichmentStatus.pending
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chunks.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    # Relationships
    document: Mapped[DocumentModel] = relationship(back_populates="chunks")
    parent: Mapped[ChunkModel | None] = relationship(
        remote_side=[id], back_populates="children"
    )
    children: Mapped[list[ChunkModel]] = relationship(back_populates="parent")

    __table_args__ = (
        Index("ix_chunks_document_id", "document_id"),
        Index("ix_chunks_embedding_status", "embedding_status"),
        Index("ix_chunks_enrichment_status", "enrichment_status"),
        Index("ix_chunks_content_hash", "content_hash"),
    )


class IngestJobModel(Base):
    """An ingest job tracking a batch pipeline run."""

    __tablename__ = "ingest_jobs"

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid, primary_key=True, default=uuid.uuid4
    )
    status: Mapped[JobStatus] = mapped_column(default=JobStatus.running)
    collection: Mapped[str | None] = mapped_column(String(100), default=None)
    profile: Mapped[str | None] = mapped_column(String(100), default=None)
    total_docs: Mapped[int] = mapped_column(Integer, default=0)
    succeeded: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    skipped: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(default=None)
    duration_seconds: Mapped[float | None] = mapped_column(
        Float, default=None
    )

    # Relationships
    errors: Mapped[list[IngestErrorModel]] = relationship(
        back_populates="job",
    )

    __table_args__ = (
        Index("ix_ingest_jobs_status", "status"),
        Index("ix_ingest_jobs_started_at", "started_at"),
    )


class IngestErrorModel(Base):
    """An error recorded during an ingest pipeline run."""

    __tablename__ = "ingest_errors"

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid, primary_key=True, default=uuid.uuid4
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ingest_jobs.id"), nullable=False
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id"), default=None
    )
    error_type: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    traceback: Mapped[str | None] = mapped_column(Text, default=None)
    step: Mapped[ErrorStep]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    # Relationships
    job: Mapped[IngestJobModel] = relationship(back_populates="errors")
    document: Mapped[DocumentModel | None] = relationship(
        back_populates="errors"
    )

    __table_args__ = (
        Index("ix_ingest_errors_job_id", "job_id"),
        Index("ix_ingest_errors_document_id", "document_id"),
        Index("ix_ingest_errors_step", "step"),
    )


class CredentialModel(Base):
    """Encrypted API credentials for embedding providers."""

    __tablename__ = "credentials"

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid, primary_key=True, default=uuid.uuid4
    )
    provider: Mapped[str] = mapped_column(
        String(50), nullable=False
    )
    name: Mapped[str] = mapped_column(
        String(100), nullable=False
    )
    encrypted_value: Mapped[str] = mapped_column(
        Text, nullable=False
    )
    base_url: Mapped[str | None] = mapped_column(
        String(1024), nullable=True, default=None
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True
    )
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )
    last_accessed_at: Mapped[datetime | None] = mapped_column(
        default=None
    )

    __table_args__ = (
        UniqueConstraint(
            "provider", "name",
            name="uq_credentials_provider_name",
        ),
        Index("ix_credentials_provider", "provider"),
    )


__all__ = [
    "Base",
    "ChunkModel",
    "CredentialModel",
    "DocumentModel",
    "DocumentStatus",
    "EmbeddingStatus",
    "EnrichmentStatus",
    "ErrorStep",
    "FileType",
    "IngestErrorModel",
    "IngestJobModel",
    "JobStatus",
    "SourceType",
]
