"""Loader for PowerPoint (.pptx) files using python-pptx."""

from __future__ import annotations

import asyncio
from pathlib import Path

from pptx import Presentation
from opentelemetry import trace

from opiko.ingest.db.pg_models import FileType
from opiko.ingest.loaders.base import BaseLoader
from opiko.ingest.models import Document
from opiko.shared.exceptions import LoaderError

tracer = trace.get_tracer(__name__)


class PptxLoader(BaseLoader):
    """Load Microsoft PowerPoint (.pptx) presentations."""

    def supports(self, source: str) -> bool:
        return Path(source).suffix.lower() in (".pptx", ".ppt")

    async def load(self, source: str) -> Document:
        try:
            with tracer.start_as_current_span("ingest.load.pptx"):
                slides_text, slide_count = await asyncio.to_thread(
                    self._extract_content, source
                )
                content = "\n\n".join(slides_text)
                return self._build_document(
                    source,
                    content,
                    FileType.pptx,
                    metadata={"slide_count": slide_count},
                )
        except LoaderError:
            raise
        except Exception as exc:
            raise LoaderError(f"Failed to load {source}: {exc}") from exc

    @staticmethod
    def _extract_content(source: str) -> tuple[list[str], int]:
        """Extract text from all slides (sync)."""
        prs = Presentation(source)
        slides_text: list[str] = []
        for i, slide in enumerate(prs.slides, 1):
            parts: list[str] = [f"--- Slide {i} ---"]
            for shape in slide.shapes:
                if shape.has_text_frame:
                    for paragraph in shape.text_frame.paragraphs:
                        text = paragraph.text.strip()
                        if text:
                            parts.append(text)
                if shape.has_table:
                    for row in shape.table.rows:
                        row_text = " | ".join(
                            cell.text.strip() for cell in row.cells
                        )
                        if row_text.strip():
                            parts.append(row_text)
            if len(parts) > 1:  # more than just the slide header
                slides_text.append("\n".join(parts))
        return slides_text, len(prs.slides)
