"""Integration tests for IngestPipeline with real PG + Mongo."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from motor.motor_asyncio import AsyncIOMotorClient

from opiko.ingest.chunking.factory import get_chunker
from opiko.ingest.coordinator import StoreCoordinator
from opiko.ingest.db.pg_models import JobStatus
from opiko.ingest.loaders.registry import create_default_registry
from opiko.ingest.pipeline import IngestPipeline
from opiko.ingest.repositories.mongo_enrichment import (
    MongoEnrichmentRepo,
)
from opiko.ingest.repositories.mongo_metadata import (
    MongoMetadataRepo,
)
from opiko.ingest.repositories.pg_chunk import PgChunkRepo
from opiko.ingest.repositories.pg_document import PgDocumentRepo
from opiko.ingest.repositories.pg_job import PgJobRepo
from opiko.shared.config import OpiKoSettings


@pytest.fixture
def mongo_db(settings: OpiKoSettings):  # type: ignore[no-untyped-def]
    client: AsyncIOMotorClient = AsyncIOMotorClient(settings.mongo_dsn)  # type: ignore[type-arg]
    db = client[settings.mongo_database + "_test"]
    yield db
    client.drop_database(db.name)
    client.close()


@pytest.fixture
def pipeline_deps(pg_session_factory, mongo_db, settings):  # type: ignore[no-untyped-def]
    doc_repo = PgDocumentRepo(pg_session_factory)
    chunk_repo = PgChunkRepo(pg_session_factory)
    job_repo = PgJobRepo(pg_session_factory)
    metadata_repo = MongoMetadataRepo(mongo_db)
    enrichment_repo = MongoEnrichmentRepo(mongo_db)
    vector_store = AsyncMock()

    coordinator = StoreCoordinator(
        pg_document_repo=doc_repo,
        pg_chunk_repo=chunk_repo,
        pg_job_repo=job_repo,
        mongo_metadata_repo=metadata_repo,
        mongo_enrichment_repo=enrichment_repo,
        vector_store=vector_store,
        settings=settings,
    )

    registry = create_default_registry()
    chunker = get_chunker(settings=settings)

    pipeline = IngestPipeline(
        registry=registry,
        chunker=chunker,
        coordinator=coordinator,
        doc_repo=doc_repo,
        job_repo=job_repo,
        settings=settings,
    )

    return {
        "pipeline": pipeline,
        "doc_repo": doc_repo,
        "chunk_repo": chunk_repo,
        "job_repo": job_repo,
        "metadata_repo": metadata_repo,
    }


async def test_ingest_markdown_file(
    pipeline_deps: dict,  # type: ignore[type-arg]
    tmp_path: Path,
) -> None:
    """Ingest a single markdown file end-to-end."""
    md = tmp_path / "test.md"
    md.write_text(
        "# Hello World\n\nThis is test content for ingestion.",
        encoding="utf-8",
    )

    pipeline: IngestPipeline = pipeline_deps["pipeline"]
    doc_repo: PgDocumentRepo = pipeline_deps["doc_repo"]

    report = await pipeline.run(str(md))

    assert report.job.status == JobStatus.completed
    assert report.job.succeeded == 1
    assert report.job.failed == 0
    assert report.errors == []

    docs = await doc_repo.list()
    assert len(docs) >= 1
    assert any(d.source == str(md) for d in docs)


async def test_ingest_directory(
    pipeline_deps: dict,  # type: ignore[type-arg]
    tmp_path: Path,
) -> None:
    """Ingest multiple files from a directory."""
    (tmp_path / "a.md").write_text("File A content", encoding="utf-8")
    (tmp_path / "b.txt").write_text("File B content", encoding="utf-8")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "c.md").write_text("File C content", encoding="utf-8")

    pipeline: IngestPipeline = pipeline_deps["pipeline"]
    report = await pipeline.run(str(tmp_path))

    assert report.job.succeeded == 3
    assert report.job.failed == 0


async def test_dedup_skips_second_ingest(
    pipeline_deps: dict,  # type: ignore[type-arg]
    tmp_path: Path,
) -> None:
    """Ingesting the same file twice skips the duplicate."""
    md = tmp_path / "dup.md"
    md.write_text("Same content", encoding="utf-8")

    pipeline: IngestPipeline = pipeline_deps["pipeline"]

    report1 = await pipeline.run(str(md))
    assert report1.job.succeeded == 1

    report2 = await pipeline.run(str(md))
    assert report2.job.skipped == 1
    assert report2.job.succeeded == 0


async def test_chunks_stored_in_pg(
    pipeline_deps: dict,  # type: ignore[type-arg]
    tmp_path: Path,
) -> None:
    """Verify chunks are persisted in PostgreSQL."""
    md = tmp_path / "chunks.md"
    md.write_text(
        "Section one content.\n\nSection two content.",
        encoding="utf-8",
    )

    pipeline: IngestPipeline = pipeline_deps["pipeline"]
    doc_repo: PgDocumentRepo = pipeline_deps["doc_repo"]
    chunk_repo: PgChunkRepo = pipeline_deps["chunk_repo"]

    await pipeline.run(str(md))

    docs = await doc_repo.list()
    assert len(docs) >= 1

    chunks = await chunk_repo.get_by_document(docs[0].id)
    assert len(chunks) >= 1
