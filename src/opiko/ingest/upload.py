"""File upload handler for the ingest pipeline."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from loguru import logger

from opiko.ingest.db.pg_models import SourceType
from opiko.ingest.loaders.registry import LoaderRegistry
from opiko.ingest.models import IngestReport, SourceProfile
from opiko.ingest.pipeline import IngestPipeline
from opiko.shared.config import OpiKoSettings
from opiko.shared.exceptions import UploadError


class UploadHandler:
    """Validates, saves, and ingests uploaded files."""

    def __init__(
        self,
        pipeline: IngestPipeline,
        registry: LoaderRegistry,
        settings: OpiKoSettings,
    ) -> None:
        self._pipeline = pipeline
        self._registry = registry
        self._settings = settings

    async def handle_upload(
        self,
        filename: str,
        content: bytes,
        *,
        collection: str = "default",
        profile: SourceProfile | None = None,
        chunking_override: dict[str, object] | None = None,
    ) -> IngestReport:
        """Validate, save to temp, run pipeline, and cleanup."""
        self._validate_file(filename, len(content))
        tmp_path = self._save_temp(filename, content)
        try:
            return await self._pipeline.run(
                str(tmp_path),
                profile,
                collection=collection,
                source_type=SourceType.upload,
                original_filename=filename,
                file_size_bytes=len(content),
                chunking_override=chunking_override,
            )
        finally:
            self._cleanup(tmp_path)

    async def handle_batch_upload(
        self,
        files: list[tuple[str, bytes]],
        *,
        collection: str = "default",
        profile: SourceProfile | None = None,
        chunking_override: dict[str, object] | None = None,
    ) -> list[IngestReport]:
        """Process multiple files, collecting all reports."""
        reports: list[IngestReport] = []
        for filename, content in files:
            try:
                report = await self.handle_upload(
                    filename,
                    content,
                    collection=collection,
                    profile=profile,
                    chunking_override=chunking_override,
                )
                reports.append(report)
            except Exception as exc:
                logger.error(
                    "Upload failed for {filename}: {error}",
                    filename=filename,
                    error=str(exc),
                )
                raise
        return reports

    def _validate_file(self, filename: str, size: int) -> None:
        """Check type support and size limit."""
        if not self._registry.supports(filename):
            msg = f"Unsupported file type: {filename}"
            raise UploadError(msg)

        max_bytes = self._settings.max_upload_size_mb * 1024 * 1024
        if size > max_bytes:
            msg = (
                f"File too large: {size} bytes "
                f"(max {self._settings.max_upload_size_mb} MB)"
            )
            raise UploadError(msg)

    def _save_temp(self, filename: str, content: bytes) -> Path:
        """Write content to a temp file, preserving extension."""
        suffix = Path(filename).suffix
        upload_dir = self._settings.upload_dir
        _fd, tmp_path_str = tempfile.mkstemp(
            prefix="opiko_upload_",
            suffix=suffix,
            dir=upload_dir,
        )
        tmp_path = Path(tmp_path_str)
        try:
            tmp_path.write_bytes(content)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
        return tmp_path

    def _cleanup(self, path: Path) -> None:
        """Delete temp file."""
        try:
            if path.is_file():
                path.unlink(missing_ok=True)
            elif path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            logger.warning(
                "Failed to clean up temp file: {path}",
                path=str(path),
            )
