"""Concrete cleaner implementations."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from io import StringIO

from opentelemetry import trace

from opiko.ingest.cleaning.base import BaseCleaner
from opiko.ingest.models import CleaningConfig
from opiko.shared.exceptions import CleanerError

tracer = trace.get_tracer(__name__)


# ---------------------------------------------------------------------------
# HtmlStripper
# ---------------------------------------------------------------------------


class _LinkAwareParser(HTMLParser):
    """HTML parser that optionally preserves links and table content."""

    def __init__(
        self,
        *,
        preserve_links: bool = False,
        preserve_tables: bool = False,
    ) -> None:
        super().__init__()
        self._preserve_links = preserve_links
        self._preserve_tables = preserve_tables
        self._output = StringIO()
        self._current_href: str | None = None
        self._link_text = StringIO()
        self._in_link = False
        self._in_table = False
        self._table_row: list[str] = []
        self._table_cell = StringIO()
        self._in_cell = False
        self._skip_tags: set[str] = {"script", "style"}
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._skip_tags:
            self._skip_depth += 1
            return

        if self._preserve_links and tag == "a":
            self._in_link = True
            self._link_text = StringIO()
            attr_dict = dict(attrs)
            self._current_href = attr_dict.get("href")

        if self._preserve_tables:
            if tag == "table":
                self._in_table = True
            elif tag in ("td", "th") and self._in_table:
                self._in_cell = True
                self._table_cell = StringIO()
            elif tag == "tr" and self._in_table:
                self._table_row = []

        if tag == "br":
            self._write("\n")
        elif tag in ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li"):
            self._write("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._skip_tags and self._skip_depth > 0:
            self._skip_depth -= 1
            return

        if self._preserve_links and tag == "a" and self._in_link:
            link_text = self._link_text.getvalue()
            if self._current_href:
                self._write(f"[{link_text}]({self._current_href})")
            else:
                self._write(link_text)
            self._in_link = False
            self._current_href = None

        if self._preserve_tables:
            if tag in ("td", "th") and self._in_cell:
                self._table_row.append(self._table_cell.getvalue().strip())
                self._in_cell = False
            elif tag == "tr" and self._in_table and self._table_row:
                self._write(" | ".join(self._table_row) + "\n")
            elif tag == "table":
                self._in_table = False

        if tag in ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote"):
            self._write("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_link:
            self._link_text.write(data)
            return
        if self._in_cell:
            self._table_cell.write(data)
            return
        self._write(data)

    def _write(self, text: str) -> None:
        self._output.write(text)

    def get_output(self) -> str:
        return self._output.getvalue()


class HtmlStripper(BaseCleaner):
    """Removes HTML tags from document text.

    Options:
        preserve_links: Keep links in ``[text](url)`` markdown format.
        preserve_tables: Keep table content as pipe-delimited text.
    """

    def __init__(self, config: CleaningConfig) -> None:
        self._preserve_links = config.preserve_links
        self._preserve_tables = config.preserve_tables

    async def clean(self, text: str) -> str:
        try:
            with tracer.start_as_current_span("ingest.clean.html_strip") as span:
                span.set_attribute("cleaner.strategy", "html_stripper")
                span.set_attribute("cleaner.preserve_links", self._preserve_links)
                span.set_attribute("cleaner.preserve_tables", self._preserve_tables)

                parser = _LinkAwareParser(
                    preserve_links=self._preserve_links,
                    preserve_tables=self._preserve_tables,
                )
                parser.feed(text)
                result = parser.get_output()

                span.set_attribute("text.length.before", len(text))
                span.set_attribute("text.length.after", len(result))
                return result
        except CleanerError:
            raise
        except Exception as exc:
            raise CleanerError(f"HTML stripping failed: {exc}") from exc


# ---------------------------------------------------------------------------
# WhitespaceNormalizer
# ---------------------------------------------------------------------------


class WhitespaceNormalizer(BaseCleaner):
    """Collapses multiple whitespace and newlines.

    Options:
        collapse_newlines: Collapse three-or-more consecutive newlines into
            a double newline.
        trim: Strip leading and trailing whitespace from the entire text.
    """

    def __init__(self, config: CleaningConfig) -> None:
        self._collapse_newlines = config.collapse_newlines
        self._trim = config.trim

    async def clean(self, text: str) -> str:
        try:
            with tracer.start_as_current_span("ingest.clean.whitespace") as span:
                span.set_attribute("cleaner.strategy", "whitespace_normalizer")
                span.set_attribute("cleaner.collapse_newlines", self._collapse_newlines)
                span.set_attribute("cleaner.trim", self._trim)

                result = text

                # Collapse runs of spaces/tabs (but not newlines) into single space
                result = re.sub(r"[^\S\n]+", " ", result)

                if self._collapse_newlines:
                    # Three or more newlines (possibly separated by whitespace) -> double newline
                    result = re.sub(r"(\s*\n\s*){3,}", "\n\n", result)

                if self._trim:
                    result = result.strip()

                span.set_attribute("text.length.before", len(text))
                span.set_attribute("text.length.after", len(result))
                return result
        except CleanerError:
            raise
        except Exception as exc:
            raise CleanerError(f"Whitespace normalization failed: {exc}") from exc


# ---------------------------------------------------------------------------
# HeaderFooterRemover
# ---------------------------------------------------------------------------


class HeaderFooterRemover(BaseCleaner):
    """Removes the first N and/or last N lines from document text.

    Options:
        header_lines: Number of lines to remove from the beginning.
        footer_lines: Number of lines to remove from the end.
    """

    def __init__(self, config: CleaningConfig) -> None:
        self._header_lines = config.header_lines
        self._footer_lines = config.footer_lines

    async def clean(self, text: str) -> str:
        try:
            with tracer.start_as_current_span("ingest.clean.header_footer") as span:
                span.set_attribute("cleaner.strategy", "header_footer_remover")
                span.set_attribute("cleaner.header_lines", self._header_lines)
                span.set_attribute("cleaner.footer_lines", self._footer_lines)

                lines = text.splitlines(keepends=True)
                total = len(lines)

                start = min(self._header_lines, total)
                end = max(start, total - self._footer_lines)
                result = "".join(lines[start:end])

                span.set_attribute("text.length.before", len(text))
                span.set_attribute("text.length.after", len(result))
                span.set_attribute("lines.total", total)
                span.set_attribute("lines.kept", end - start)
                return result
        except CleanerError:
            raise
        except Exception as exc:
            raise CleanerError(f"Header/footer removal failed: {exc}") from exc
