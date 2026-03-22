"""Tests for IngestPipeline."""

from __future__ import annotations

import unittest.mock
import uuid
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from opiko.ingest.db.pg_models import (
    DocumentStatus,
    FileType,
    JobStatus,
    SourceType,
)
from opiko.ingest.models import (
    Chunk,
    ChunkingConfig,
    Document,
    IngestJob,
    SourceProfile,
)
from opiko.ingest.pipeline import IngestPipeline
from opiko.shared.config import OpiKoSettings


def _make_settings() -> OpiKoSettings:
    return OpiKoSettings(
        pipeline_concurrency=2,
        pg_password="test",
    )


def _make_document(
    source: str = "test.md",
    content: str = "content",
) -> Document:
    now = datetime.now(UTC)
    return Document(
        id=uuid.uuid4(),
        source=source,
        content=content,
        file_type=FileType.markdown,
        content_hash="a" * 64,
        status=DocumentStatus.pending,
        created_at=now,
        updated_at=now,
    )


def _make_chunk(doc_id: uuid.UUID) -> Chunk:
    return Chunk(
        id=uuid.uuid4(),
        document_id=doc_id,
        content="chunk text",
        chunk_index=0,
        total_chunks=1,
        content_hash="b" * 64,
        created_at=datetime.now(UTC),
    )


def _make_job() -> IngestJob:
    return IngestJob(
        id=uuid.uuid4(),
        status=JobStatus.running,
        started_at=datetime.now(UTC),
    )


def _build_pipeline(
    *,
    registry: MagicMock | None = None,
    chunker: AsyncMock | None = None,
    coordinator: AsyncMock | None = None,
    doc_repo: AsyncMock | None = None,
    job_repo: AsyncMock | None = None,
    settings: OpiKoSettings | None = None,
) -> tuple[IngestPipeline, dict[str, MagicMock | AsyncMock]]:
    reg = registry or MagicMock()
    chk = chunker or AsyncMock()
    coord = coordinator or AsyncMock()
    drepo = doc_repo or AsyncMock()
    jrepo = job_repo or AsyncMock()
    sett = settings or _make_settings()

    # Default: job_repo.create returns the job, get_by_id returns it
    job = _make_job()
    jrepo.create = AsyncMock(return_value=job)
    jrepo.get_by_id = AsyncMock(
        return_value=job.model_copy(
            update={"status": JobStatus.completed},
        ),
    )
    jrepo.update_stats = AsyncMock()
    jrepo.record_error = AsyncMock(side_effect=lambda e: e)

    pipeline = IngestPipeline(
        registry=reg,
        chunker=chk,
        coordinator=coord,
        doc_repo=drepo,
        job_repo=jrepo,
        settings=sett,
    )
    return pipeline, {
        "registry": reg,
        "chunker": chk,
        "coordinator": coord,
        "doc_repo": drepo,
        "job_repo": jrepo,
    }


class TestDiscoverSources:
    def test_single_file(self, tmp_path: Path) -> None:
        f = tmp_path / "doc.md"
        f.write_text("x")

        pipeline, _ = _build_pipeline()
        result = pipeline._discover_sources(str(f))
        assert result == [str(f)]

    def test_directory_recursive(self, tmp_path: Path) -> None:
        sub = tmp_path / "sub"
        sub.mkdir()
        (tmp_path / "a.md").write_text("x")
        (sub / "b.txt").write_text("y")
        (sub / "c.csv").write_text("z")

        reg = MagicMock()
        reg.supports = MagicMock(
            side_effect=lambda s: s.endswith((".md", ".txt")),
        )

        pipeline, _ = _build_pipeline(registry=reg)
        result = pipeline._discover_sources(str(tmp_path))

        assert len(result) == 2
        assert any("a.md" in r for r in result)
        assert any("b.txt" in r for r in result)

    def test_url(self) -> None:
        pipeline, _ = _build_pipeline()
        result = pipeline._discover_sources(
            "https://example.com/page",
        )
        assert result == ["https://example.com/page"]

    def test_s3_uri(self) -> None:
        pipeline, _ = _build_pipeline()
        result = pipeline._discover_sources(
            "s3://bucket/key.pdf",
        )
        assert result == ["s3://bucket/key.pdf"]


class TestIngestPipeline:
    @pytest.mark.asyncio
    async def test_successful_ingest(
        self,
        tmp_path: Path,
    ) -> None:
        f = tmp_path / "test.md"
        f.write_text("content")

        doc = _make_document(str(f))
        chunks = [_make_chunk(doc.id)]

        loader = AsyncMock()
        loader.load = AsyncMock(return_value=doc)
        loader.supports = MagicMock(return_value=True)

        reg = MagicMock()
        reg.get_loader = MagicMock(return_value=loader)
        reg.supports = MagicMock(return_value=True)

        chk = AsyncMock()
        chk.chunk = AsyncMock(return_value=chunks)

        drepo = AsyncMock()
        drepo.get_by_hash = AsyncMock(return_value=None)
        drepo.update_status = AsyncMock()

        coord = AsyncMock()
        coord.ingest_document = AsyncMock()

        pipeline, _deps = _build_pipeline(
            registry=reg,
            chunker=chk,
            coordinator=coord,
            doc_repo=drepo,
        )

        report = await pipeline.run(str(f))

        coord.ingest_document.assert_awaited_once()
        drepo.update_status.assert_awaited_once()
        assert report.job.status == JobStatus.completed

    @pytest.mark.asyncio
    async def test_dedup_skips_existing(
        self,
        tmp_path: Path,
    ) -> None:
        f = tmp_path / "test.md"
        f.write_text("content")

        doc = _make_document(str(f))
        existing = _make_document(str(f))

        loader = AsyncMock()
        loader.load = AsyncMock(return_value=doc)

        reg = MagicMock()
        reg.get_loader = MagicMock(return_value=loader)
        reg.supports = MagicMock(return_value=True)

        drepo = AsyncMock()
        drepo.get_by_hash = AsyncMock(return_value=existing)

        coord = AsyncMock()

        pipeline, _ = _build_pipeline(
            registry=reg,
            coordinator=coord,
            doc_repo=drepo,
        )

        await pipeline.run(str(f))

        coord.ingest_document.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_error_continues_pipeline(
        self,
        tmp_path: Path,
    ) -> None:
        good = tmp_path / "good.md"
        good.write_text("content")
        bad = tmp_path / "bad.md"
        bad.write_text("content")

        good_doc = _make_document(str(good))
        good_chunks = [_make_chunk(good_doc.id)]

        loader_good = AsyncMock()
        loader_good.load = AsyncMock(return_value=good_doc)
        loader_bad = AsyncMock()
        loader_bad.load = AsyncMock(
            side_effect=RuntimeError("fail"),
        )

        def _get_loader(source: str) -> AsyncMock:
            if "bad" in source:
                return loader_bad
            return loader_good

        reg = MagicMock()
        reg.get_loader = MagicMock(side_effect=_get_loader)
        reg.supports = MagicMock(return_value=True)

        chk = AsyncMock()
        chk.chunk = AsyncMock(return_value=good_chunks)

        drepo = AsyncMock()
        drepo.get_by_hash = AsyncMock(return_value=None)
        drepo.update_status = AsyncMock()

        coord = AsyncMock()
        coord.ingest_document = AsyncMock()

        pipeline, deps = _build_pipeline(
            registry=reg,
            chunker=chk,
            coordinator=coord,
            doc_repo=drepo,
        )

        await pipeline.run(str(tmp_path))

        # Good file was processed
        coord.ingest_document.assert_awaited_once()
        # Error was recorded
        deps["job_repo"].record_error.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_job_status_partial(
        self,
        tmp_path: Path,
    ) -> None:
        good = tmp_path / "good.md"
        good.write_text("ok")
        bad = tmp_path / "bad.md"
        bad.write_text("nope")

        good_doc = _make_document(str(good))

        def _get_loader(source: str) -> AsyncMock:
            loader = AsyncMock()
            if "bad" in source:
                loader.load = AsyncMock(
                    side_effect=RuntimeError("err"),
                )
            else:
                loader.load = AsyncMock(return_value=good_doc)
            return loader

        reg = MagicMock()
        reg.get_loader = MagicMock(side_effect=_get_loader)
        reg.supports = MagicMock(return_value=True)

        chk = AsyncMock()
        chk.chunk = AsyncMock(return_value=[])

        drepo = AsyncMock()
        drepo.get_by_hash = AsyncMock(return_value=None)
        drepo.update_status = AsyncMock()

        coord = AsyncMock()

        jrepo = AsyncMock()
        job = _make_job()
        jrepo.create = AsyncMock(return_value=job)
        jrepo.update_stats = AsyncMock()
        jrepo.record_error = AsyncMock(side_effect=lambda e: e)

        # Return partial status
        jrepo.get_by_id = AsyncMock(
            return_value=job.model_copy(
                update={"status": JobStatus.partial},
            ),
        )

        pipeline, _ = _build_pipeline(
            registry=reg,
            chunker=chk,
            coordinator=coord,
            doc_repo=drepo,
            job_repo=jrepo,
        )

        await pipeline.run(str(tmp_path))

        # Verify update_stats was called with partial
        calls = jrepo.update_stats.call_args_list
        final_call = calls[-1]
        assert final_call.kwargs.get("status") == JobStatus.partial


class TestProfileChunking:
    @pytest.mark.asyncio
    async def test_profile_chunking_config_used(
        self,
        tmp_path: Path,
    ) -> None:
        """When a profile is provided, its chunking config is used."""
        f = tmp_path / "test.md"
        f.write_text("content")

        doc = _make_document(str(f))
        chunks = [_make_chunk(doc.id)]

        loader = AsyncMock()
        loader.load = AsyncMock(return_value=doc)

        reg = MagicMock()
        reg.get_loader = MagicMock(return_value=loader)
        reg.supports = MagicMock(return_value=True)

        default_chunker = AsyncMock()
        default_chunker.chunk = AsyncMock(return_value=chunks)

        drepo = AsyncMock()
        drepo.get_by_hash = AsyncMock(return_value=None)
        drepo.update_status = AsyncMock()

        coord = AsyncMock()
        coord.ingest_document = AsyncMock()

        pipeline, _ = _build_pipeline(
            registry=reg,
            chunker=default_chunker,
            coordinator=coord,
            doc_repo=drepo,
        )

        profile = SourceProfile(
            name="custom",
            chunking=ChunkingConfig(
                strategy="recursive",
                chunk_size=256,
                chunk_overlap=25,
            ),
        )

        with unittest.mock.patch(
            "opiko.ingest.chunking.factory.get_chunker",
        ) as mock_factory:
            profile_chunker = AsyncMock()
            profile_chunker.chunk = AsyncMock(return_value=chunks)
            mock_factory.return_value = profile_chunker

            await pipeline.run(str(f), profile=profile)

            mock_factory.assert_called_once_with(
                config=profile.chunking,
            )
            profile_chunker.chunk.assert_awaited_once()
            default_chunker.chunk.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_no_profile_uses_default_chunker(
        self,
        tmp_path: Path,
    ) -> None:
        """Without a profile, the default chunker is used."""
        f = tmp_path / "test.md"
        f.write_text("content")

        doc = _make_document(str(f))
        chunks = [_make_chunk(doc.id)]

        loader = AsyncMock()
        loader.load = AsyncMock(return_value=doc)

        reg = MagicMock()
        reg.get_loader = MagicMock(return_value=loader)
        reg.supports = MagicMock(return_value=True)

        default_chunker = AsyncMock()
        default_chunker.chunk = AsyncMock(return_value=chunks)

        drepo = AsyncMock()
        drepo.get_by_hash = AsyncMock(return_value=None)
        drepo.update_status = AsyncMock()

        coord = AsyncMock()
        coord.ingest_document = AsyncMock()

        pipeline, _ = _build_pipeline(
            registry=reg,
            chunker=default_chunker,
            coordinator=coord,
            doc_repo=drepo,
        )

        await pipeline.run(str(f))

        default_chunker.chunk.assert_awaited_once()


class TestSourceTypeDetection:
    def test_auto_detect_path(self) -> None:
        assert IngestPipeline._detect_source_type("/data/file.pdf") == SourceType.path

    def test_auto_detect_url(self) -> None:
        assert (
            IngestPipeline._detect_source_type("https://example.com/doc.pdf")
            == SourceType.url
        )

    def test_auto_detect_http(self) -> None:
        assert (
            IngestPipeline._detect_source_type("http://example.com/doc.pdf")
            == SourceType.url
        )

    def test_auto_detect_s3(self) -> None:
        assert (
            IngestPipeline._detect_source_type("s3://bucket/key.pdf") == SourceType.s3
        )


class TestUploadMetadata:
    @pytest.mark.asyncio
    async def test_upload_metadata_propagated(
        self,
        tmp_path: Path,
    ) -> None:
        f = tmp_path / "test.pdf"
        f.write_text("content")

        doc = _make_document(str(f))
        chunks = [_make_chunk(doc.id)]

        loader = AsyncMock()
        loader.load = AsyncMock(return_value=doc)

        reg = MagicMock()
        reg.get_loader = MagicMock(return_value=loader)
        reg.supports = MagicMock(return_value=True)

        chk = AsyncMock()
        chk.chunk = AsyncMock(return_value=chunks)

        drepo = AsyncMock()
        drepo.get_by_hash = AsyncMock(return_value=None)
        drepo.update_status = AsyncMock()

        coord = AsyncMock()
        coord.ingest_document = AsyncMock()

        pipeline, _ = _build_pipeline(
            registry=reg,
            chunker=chk,
            coordinator=coord,
            doc_repo=drepo,
        )

        await pipeline.run(
            str(f),
            source_type=SourceType.upload,
            original_filename="uploaded.pdf",
            file_size_bytes=12345,
        )

        # Verify the document passed to coordinator has upload metadata
        call_args = coord.ingest_document.call_args
        ingested_doc = call_args.args[0]
        assert ingested_doc.source_type == SourceType.upload
        assert ingested_doc.original_filename == "uploaded.pdf"
        assert ingested_doc.file_size_bytes == 12345
