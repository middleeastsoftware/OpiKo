"""Loader for web URLs using httpx + BeautifulSoup."""

from __future__ import annotations

import httpx
from bs4 import BeautifulSoup
from opentelemetry import trace

from opiko.ingest.db.pg_models import FileType
from opiko.ingest.loaders.base import BaseLoader
from opiko.ingest.models import Document
from opiko.shared.exceptions import LoaderError

tracer = trace.get_tracer(__name__)


class UrlLoader(BaseLoader):
    """Fetch a URL and extract text content."""

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self._client = client

    def supports(self, source: str) -> bool:
        return source.startswith(("http://", "https://"))

    async def load(self, source: str) -> Document:
        try:
            with tracer.start_as_current_span("ingest.load.url"):
                raw_bytes, html = await self._fetch(source)
                soup = BeautifulSoup(html, "html.parser")
                content = soup.get_text(separator="\n", strip=True)
                return self._build_document(
                    source,
                    content,
                    FileType.url,
                    metadata={"url": source},
                    raw_bytes=raw_bytes,
                )
        except LoaderError:
            raise
        except Exception as exc:
            raise LoaderError(f"Failed to load {source}: {exc}") from exc

    async def _fetch(self, url: str) -> tuple[bytes, str]:
        if self._client is not None:
            resp = await self._client.get(url)
            resp.raise_for_status()
            return resp.content, resp.text
        async with httpx.AsyncClient() as client:
            resp = await client.get(url)
            resp.raise_for_status()
            return resp.content, resp.text
