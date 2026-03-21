"""Loader for DOCX files using python-docx."""

from __future__ import annotations

import asyncio
from pathlib import Path

import docx
from opentelemetry import trace

from opiko.ingest.db.pg_models import FileType
from opiko.ingest.loaders.base import BaseLoader
from opiko.ingest.models import Document
from opiko.shared.exceptions import LoaderError

tracer = trace.get_tracer(__name__)


class DocxLoader(BaseLoader):
    """Load Microsoft Word (.docx) documents."""

    def supports(self, source: str) -> bool:
        return Path(source).suffix.lower() == ".docx"

    async def load(self, source: str) -> Document:
        try:
            with tracer.start_as_current_span("ingest.load.docx"):
                raw = await asyncio.to_thread(Path(source).read_bytes)
                paragraphs, headings = await asyncio.to_thread(
                    self._extract_content, source
                )
                content = "\n\n".join(paragraphs)
                return self._build_document(
                    source,
                    content,
                    FileType.docx,
                    metadata={"headings": headings},
                    raw_bytes=raw,
                )
        except LoaderError:
            raise
        except Exception as exc:
            raise LoaderError(f"Failed to load {source}: {exc}") from exc

    @staticmethod
    def _extract_content(source: str) -> tuple[list[str], list[str]]:
        """Extract paragraphs and heading structure from a DOCX (sync)."""
        document = docx.Document(source)
        paragraphs: list[str] = []
        headings: list[str] = []
        for para in document.paragraphs:
            text = para.text.strip()
            if not text:
                continue
            paragraphs.append(text)
            if para.style and para.style.name and para.style.name.startswith("Heading"):
                headings.append(text)
        return paragraphs, headings
