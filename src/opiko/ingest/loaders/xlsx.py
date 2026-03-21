"""Loader for Excel (.xlsx) files using openpyxl."""

from __future__ import annotations

import asyncio
from pathlib import Path

from openpyxl import load_workbook
from opentelemetry import trace

from opiko.ingest.db.pg_models import FileType
from opiko.ingest.loaders.base import BaseLoader
from opiko.ingest.models import Document
from opiko.shared.exceptions import LoaderError

tracer = trace.get_tracer(__name__)


class XlsxLoader(BaseLoader):
    """Load Microsoft Excel (.xlsx, .xls) spreadsheets."""

    def supports(self, source: str) -> bool:
        return Path(source).suffix.lower() in (".xlsx", ".xls")

    async def load(self, source: str) -> Document:
        try:
            with tracer.start_as_current_span("ingest.load.xlsx"):
                sheets_text, sheet_count = await asyncio.to_thread(
                    self._extract_content, source
                )
                content = "\n\n".join(sheets_text)
                return self._build_document(
                    source,
                    content,
                    FileType.xlsx,
                    metadata={"sheet_count": sheet_count},
                )
        except LoaderError:
            raise
        except Exception as exc:
            raise LoaderError(f"Failed to load {source}: {exc}") from exc

    @staticmethod
    def _extract_content(source: str) -> tuple[list[str], int]:
        """Extract text from all sheets (sync)."""
        wb = load_workbook(source, read_only=True, data_only=True)
        sheets_text: list[str] = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            parts: list[str] = [f"--- Sheet: {sheet_name} ---"]
            for row in ws.iter_rows(values_only=True):
                cells = [str(c).strip() if c is not None else "" for c in row]
                row_text = " | ".join(cells)
                if row_text.replace("|", "").strip():
                    parts.append(row_text)
            if len(parts) > 1:
                sheets_text.append("\n".join(parts))
        wb.close()
        return sheets_text, len(wb.sheetnames)
