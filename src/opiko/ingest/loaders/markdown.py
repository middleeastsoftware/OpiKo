"""Loader for Markdown, plain text, and HTML files."""

from __future__ import annotations

import asyncio
from pathlib import Path

from opiko.ingest.db.pg_models import FileType
from opiko.ingest.loaders.base import BaseLoader
from opiko.ingest.models import Document
from opiko.shared.exceptions import LoaderError

_EXT_MAP: dict[str, FileType] = {
    ".md": FileType.markdown,
    ".markdown": FileType.markdown,
    ".txt": FileType.txt,
    ".html": FileType.html,
    ".htm": FileType.html,
    ".csv": FileType.csv,
    ".json": FileType.txt,
    ".xml": FileType.txt,
    ".yaml": FileType.txt,
    ".yml": FileType.txt,
    ".rst": FileType.txt,
    ".log": FileType.txt,
}


class MarkdownLoader(BaseLoader):
    """Load Markdown, plain-text, and HTML files."""

    def supports(self, source: str) -> bool:
        return Path(source).suffix.lower() in _EXT_MAP

    async def load(self, source: str) -> Document:
        try:
            path = Path(source)
            raw = await asyncio.to_thread(path.read_bytes)
            content = raw.decode("utf-8")
            file_type = _EXT_MAP[path.suffix.lower()]
            return self._build_document(
                source,
                content,
                file_type,
                raw_bytes=raw,
            )
        except LoaderError:
            raise
        except Exception as exc:
            raise LoaderError(f"Failed to load {source}: {exc}") from exc
