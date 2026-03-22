"""Loader for S3-compatible cloud storage."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from opentelemetry import trace

from opiko.ingest.loaders.base import BaseLoader
from opiko.ingest.models import Document
from opiko.shared.exceptions import LoaderError

if TYPE_CHECKING:
    from opiko.ingest.loaders.registry import LoaderRegistry

tracer = trace.get_tracer(__name__)


class CloudLoader(BaseLoader):
    """Download objects from S3 and delegate to the appropriate loader."""

    def __init__(self, registry: LoaderRegistry) -> None:
        try:
            import aiobotocore  # noqa: F401
        except ImportError as exc:
            msg = "Install cloud dependencies: uv add --group cloud"
            raise ImportError(msg) from exc
        self._registry = registry

    def supports(self, source: str) -> bool:
        return source.startswith("s3://")

    async def load(self, source: str) -> Document:
        try:
            with tracer.start_as_current_span("ingest.load.cloud"):
                bucket, key = self._parse_s3_uri(source)
                suffix = Path(key).suffix
                local_path = await self._download(bucket, key, suffix)
                try:
                    loader = self._registry.get_loader(local_path)
                    doc = await loader.load(local_path)
                    # Use raw_bytes from delegated loader, or read from temp file
                    raw = doc.raw_bytes or await asyncio.to_thread(
                        Path(local_path).read_bytes
                    )
                    # Rebuild with original S3 source
                    return self._build_document(
                        source,
                        doc.content,
                        doc.file_type,
                        metadata={**doc.metadata, "s3_bucket": bucket, "s3_key": key},
                        raw_bytes=raw,
                    )
                finally:
                    await asyncio.to_thread(Path(local_path).unlink, missing_ok=True)
        except LoaderError:
            raise
        except Exception as exc:
            raise LoaderError(f"Failed to load {source}: {exc}") from exc

    @staticmethod
    def _parse_s3_uri(uri: str) -> tuple[str, str]:
        without_scheme = uri[len("s3://") :]
        bucket, _, key = without_scheme.partition("/")
        if not key:
            msg = f"Invalid S3 URI (no key): {uri}"
            raise LoaderError(msg)
        return bucket, key

    @staticmethod
    async def _download(bucket: str, key: str, suffix: str) -> str:
        import aiobotocore.session

        session = aiobotocore.session.get_session()
        async with session.create_client("s3") as client:
            resp = await client.get_object(Bucket=bucket, Key=key)
            data = await resp["Body"].read()

        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(data)
        return tmp.name
