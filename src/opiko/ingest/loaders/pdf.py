"""Loader for PDF files using PyMuPDF."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pymupdf
from opentelemetry import trace

from opiko.ingest.db.pg_models import FileType
from opiko.ingest.loaders.base import BaseLoader
from opiko.ingest.models import Document
from opiko.shared.exceptions import LoaderError

tracer = trace.get_tracer(__name__)


class PdfLoader(BaseLoader):
    """Load PDF documents via PyMuPDF."""

    def supports(self, source: str) -> bool:
        return Path(source).suffix.lower() == ".pdf"

    async def load(self, source: str) -> Document:
        try:
            with tracer.start_as_current_span("ingest.load.pdf"):
                raw = await asyncio.to_thread(Path(source).read_bytes)
                pages = await asyncio.to_thread(self._extract_pages, source)
                content = "\n\n".join(pages)
                return self._build_document(
                    source,
                    content,
                    FileType.pdf,
                    metadata={"page_count": len(pages)},
                    raw_bytes=raw,
                )
        except LoaderError:
            raise
        except Exception as exc:
            raise LoaderError(f"Failed to load {source}: {exc}") from exc

    @staticmethod
    def _extract_pages(source: str) -> list[str]:
        """Extract text from each page of a PDF (sync)."""
        pages: list[str] = []
        with pymupdf.open(source) as doc:  # type: ignore[no-untyped-call]
            for page in doc:
                text = page.get_text()
                if text.strip():
                    pages.append(text)
        return pages
