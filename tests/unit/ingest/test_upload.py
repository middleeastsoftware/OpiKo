"""Tests for UploadHandler."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from opiko.ingest.db.pg_models import JobStatus, SourceType
from opiko.ingest.models import IngestJob, IngestReport
from opiko.ingest.upload import UploadHandler
from opiko.shared.config import OpiKoSettings
from opiko.shared.exceptions import UploadError


def _make_settings(**overrides) -> OpiKoSettings:
    defaults = {"pg_password": "test", "max_upload_size_mb": 10}
    defaults.update(overrides)
    return OpiKoSettings(**defaults)


def _make_report() -> IngestReport:
    job = IngestJob(
        id=uuid.uuid4(),
        status=JobStatus.completed,
        total_docs=1,
        succeeded=1,
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
        duration_seconds=0.5,
    )
    return IngestReport(job=job, errors=[])


def _build_handler(
    *,
    pipeline: AsyncMock | None = None,
    registry: MagicMock | None = None,
    settings: OpiKoSettings | None = None,
) -> UploadHandler:
    p = pipeline or AsyncMock()
    r = registry or MagicMock()
    s = settings or _make_settings()
    return UploadHandler(p, r, s)


class TestValidation:
    def test_validate_unsupported_type(self) -> None:
        registry = MagicMock()
        registry.supports = MagicMock(return_value=False)
        handler = _build_handler(registry=registry)

        with pytest.raises(UploadError, match="Unsupported file type"):
            handler._validate_file("data.csv", 100)

    def test_validate_too_large(self) -> None:
        registry = MagicMock()
        registry.supports = MagicMock(return_value=True)
        settings = _make_settings(max_upload_size_mb=1)
        handler = _build_handler(registry=registry, settings=settings)

        with pytest.raises(UploadError, match="File too large"):
            handler._validate_file("report.pdf", 2 * 1024 * 1024)

    def test_validate_supported_and_within_limit(self) -> None:
        registry = MagicMock()
        registry.supports = MagicMock(return_value=True)
        handler = _build_handler(registry=registry)

        # Should not raise
        handler._validate_file("report.pdf", 1024)


class TestHandleUpload:
    @pytest.mark.asyncio
    async def test_handle_upload_success(self, tmp_path: Path) -> None:
        report = _make_report()
        pipeline = AsyncMock()
        pipeline.run = AsyncMock(return_value=report)

        registry = MagicMock()
        registry.supports = MagicMock(return_value=True)

        settings = _make_settings(upload_dir=str(tmp_path))
        handler = _build_handler(
            pipeline=pipeline,
            registry=registry,
            settings=settings,
        )

        result = await handler.handle_upload(
            "test.pdf",
            b"fake pdf content",
            collection="docs",
        )

        assert result.job.status == JobStatus.completed
        pipeline.run.assert_awaited_once()
        call_kwargs = pipeline.run.call_args
        assert call_kwargs.kwargs["source_type"] == SourceType.upload
        assert call_kwargs.kwargs["original_filename"] == "test.pdf"
        assert call_kwargs.kwargs["file_size_bytes"] == len(b"fake pdf content")

        # Verify temp file was cleaned up
        remaining = list(tmp_path.glob("opiko_upload_*"))
        assert len(remaining) == 0

    @pytest.mark.asyncio
    async def test_handle_upload_cleanup_on_failure(
        self,
        tmp_path: Path,
    ) -> None:
        pipeline = AsyncMock()
        pipeline.run = AsyncMock(side_effect=RuntimeError("pipeline error"))

        registry = MagicMock()
        registry.supports = MagicMock(return_value=True)

        settings = _make_settings(upload_dir=str(tmp_path))
        handler = _build_handler(
            pipeline=pipeline,
            registry=registry,
            settings=settings,
        )

        with pytest.raises(RuntimeError, match="pipeline error"):
            await handler.handle_upload("test.pdf", b"content")

        # Verify temp file was still cleaned up
        remaining = list(tmp_path.glob("opiko_upload_*"))
        assert len(remaining) == 0


class TestBatchUpload:
    @pytest.mark.asyncio
    async def test_batch_upload_success(self, tmp_path: Path) -> None:
        report = _make_report()
        pipeline = AsyncMock()
        pipeline.run = AsyncMock(return_value=report)

        registry = MagicMock()
        registry.supports = MagicMock(return_value=True)

        settings = _make_settings(upload_dir=str(tmp_path))
        handler = _build_handler(
            pipeline=pipeline,
            registry=registry,
            settings=settings,
        )

        results = await handler.handle_batch_upload(
            [("a.pdf", b"aaa"), ("b.md", b"bbb")],
            collection="test",
        )
        assert len(results) == 2
        assert pipeline.run.await_count == 2
