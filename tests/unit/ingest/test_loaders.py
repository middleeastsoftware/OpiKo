"""Tests for document loaders."""

from __future__ import annotations

import hashlib
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from opiko.ingest.db.pg_models import DocumentStatus, FileType
from opiko.ingest.loaders.base import BaseLoader
from opiko.ingest.loaders.docx import DocxLoader
from opiko.ingest.loaders.markdown import MarkdownLoader
from opiko.ingest.loaders.pdf import PdfLoader
from opiko.ingest.loaders.registry import LoaderRegistry, create_default_registry
from opiko.ingest.loaders.url import UrlLoader
from opiko.shared.exceptions import LoaderError


class TestComputeHash:
    def test_returns_sha256_hex(self) -> None:
        content = "hello world"
        expected = hashlib.sha256(content.encode("utf-8")).hexdigest()
        assert BaseLoader._compute_hash(content) == expected

    def test_different_content_different_hash(self) -> None:
        assert BaseLoader._compute_hash("a") != BaseLoader._compute_hash("b")

    def test_empty_string(self) -> None:
        expected = hashlib.sha256(b"").hexdigest()
        assert BaseLoader._compute_hash("") == expected


class TestBuildDocument:
    def test_fields_populated(self) -> None:
        loader = MarkdownLoader()
        doc = loader._build_document("test.md", "content", FileType.markdown)
        assert doc.source == "test.md"
        assert doc.content == "content"
        assert doc.file_type == FileType.markdown
        assert doc.content_hash == BaseLoader._compute_hash("content")
        assert doc.status == DocumentStatus.pending
        assert doc.id is not None
        assert doc.created_at is not None
        assert doc.updated_at is not None

    def test_metadata_passed(self) -> None:
        loader = MarkdownLoader()
        doc = loader._build_document(
            "test.md", "x", FileType.markdown, metadata={"key": "val"}
        )
        assert doc.metadata == {"key": "val"}

    def test_metadata_defaults_empty(self) -> None:
        loader = MarkdownLoader()
        doc = loader._build_document("test.md", "x", FileType.markdown)
        assert doc.metadata == {}


class TestMarkdownLoader:
    def test_supports_md(self) -> None:
        loader = MarkdownLoader()
        assert loader.supports("doc.md") is True
        assert loader.supports("doc.markdown") is True
        assert loader.supports("DOC.MD") is True

    def test_supports_txt(self) -> None:
        loader = MarkdownLoader()
        assert loader.supports("readme.txt") is True

    def test_supports_html(self) -> None:
        loader = MarkdownLoader()
        assert loader.supports("page.html") is True
        assert loader.supports("page.htm") is True

    def test_does_not_support_pdf(self) -> None:
        loader = MarkdownLoader()
        assert loader.supports("file.pdf") is False

    def test_does_not_support_docx(self) -> None:
        loader = MarkdownLoader()
        assert loader.supports("file.docx") is False

    @pytest.mark.asyncio
    async def test_load_md_file(self, tmp_path: Path) -> None:
        md_file = tmp_path / "test.md"
        md_file.write_text("# Hello\n\nWorld", encoding="utf-8")

        loader = MarkdownLoader()
        doc = await loader.load(str(md_file))

        assert doc.content == "# Hello\n\nWorld"
        assert doc.file_type == FileType.markdown
        assert doc.source == str(md_file)
        assert len(doc.content_hash) == 64

    @pytest.mark.asyncio
    async def test_load_txt_file(self, tmp_path: Path) -> None:
        txt_file = tmp_path / "notes.txt"
        txt_file.write_text("Plain text content", encoding="utf-8")

        loader = MarkdownLoader()
        doc = await loader.load(str(txt_file))

        assert doc.content == "Plain text content"
        assert doc.file_type == FileType.txt

    @pytest.mark.asyncio
    async def test_load_html_file(self, tmp_path: Path) -> None:
        html_file = tmp_path / "page.html"
        html_file.write_text("<h1>Title</h1>", encoding="utf-8")

        loader = MarkdownLoader()
        doc = await loader.load(str(html_file))

        assert doc.content == "<h1>Title</h1>"
        assert doc.file_type == FileType.html


class TestPdfLoader:
    def test_supports_pdf(self) -> None:
        loader = PdfLoader()
        assert loader.supports("report.pdf") is True
        assert loader.supports("REPORT.PDF") is True

    def test_does_not_support_non_pdf(self) -> None:
        loader = PdfLoader()
        assert loader.supports("file.md") is False
        assert loader.supports("file.docx") is False

    @pytest.mark.asyncio
    async def test_load_pdf(self) -> None:
        mock_page1 = MagicMock()
        mock_page1.get_text.return_value = "Page one content"
        mock_page2 = MagicMock()
        mock_page2.get_text.return_value = "Page two content"

        mock_doc = MagicMock()
        mock_doc.__enter__ = MagicMock(return_value=mock_doc)
        mock_doc.__exit__ = MagicMock(return_value=False)
        mock_doc.__iter__ = MagicMock(return_value=iter([mock_page1, mock_page2]))

        with (
            patch("opiko.ingest.loaders.pdf.pymupdf.open", return_value=mock_doc),
            patch("opiko.ingest.loaders.pdf.Path.read_bytes", return_value=b"fake-pdf"),
        ):
            loader = PdfLoader()
            doc = await loader.load("test.pdf")

        assert doc.content == "Page one content\n\nPage two content"
        assert doc.file_type == FileType.pdf
        assert doc.metadata == {"page_count": 2}
        assert doc.raw_bytes == b"fake-pdf"

    @pytest.mark.asyncio
    async def test_load_pdf_skips_empty_pages(self) -> None:
        mock_page1 = MagicMock()
        mock_page1.get_text.return_value = "Content"
        mock_page2 = MagicMock()
        mock_page2.get_text.return_value = "   "

        mock_doc = MagicMock()
        mock_doc.__enter__ = MagicMock(return_value=mock_doc)
        mock_doc.__exit__ = MagicMock(return_value=False)
        mock_doc.__iter__ = MagicMock(return_value=iter([mock_page1, mock_page2]))

        with (
            patch("opiko.ingest.loaders.pdf.pymupdf.open", return_value=mock_doc),
            patch("opiko.ingest.loaders.pdf.Path.read_bytes", return_value=b"fake-pdf"),
        ):
            loader = PdfLoader()
            doc = await loader.load("test.pdf")

        assert doc.metadata == {"page_count": 1}


class TestDocxLoader:
    def test_supports_docx(self) -> None:
        loader = DocxLoader()
        assert loader.supports("file.docx") is True
        assert loader.supports("FILE.DOCX") is True

    def test_does_not_support_non_docx(self) -> None:
        loader = DocxLoader()
        assert loader.supports("file.pdf") is False
        assert loader.supports("file.doc") is False

    @pytest.mark.asyncio
    async def test_load_docx(self) -> None:
        mock_heading_style = MagicMock()
        mock_heading_style.name = "Heading 1"

        mock_body_style = MagicMock()
        mock_body_style.name = "Normal"

        mock_para1 = MagicMock()
        mock_para1.text = "Introduction"
        mock_para1.style = mock_heading_style

        mock_para2 = MagicMock()
        mock_para2.text = "Some body text."
        mock_para2.style = mock_body_style

        mock_para3 = MagicMock()
        mock_para3.text = ""
        mock_para3.style = mock_body_style

        mock_document = MagicMock()
        mock_document.paragraphs = [mock_para1, mock_para2, mock_para3]

        docx_target = "opiko.ingest.loaders.docx.docx.Document"
        with (
            patch(docx_target, return_value=mock_document),
            patch(
                "opiko.ingest.loaders.docx.Path.read_bytes", return_value=b"fake-docx"
            ),
        ):
            loader = DocxLoader()
            doc = await loader.load("test.docx")

        assert doc.content == "Introduction\n\nSome body text."
        assert doc.file_type == FileType.docx
        assert doc.metadata == {"headings": ["Introduction"]}
        assert doc.raw_bytes == b"fake-docx"


class TestUrlLoader:
    def test_supports_http(self) -> None:
        loader = UrlLoader()
        assert loader.supports("http://example.com") is True
        assert loader.supports("https://example.com/page") is True

    def test_does_not_support_non_url(self) -> None:
        loader = UrlLoader()
        assert loader.supports("file.md") is False
        assert loader.supports("s3://bucket/key") is False

    @pytest.mark.asyncio
    async def test_load_url(self) -> None:
        html = "<html><body><h1>Title</h1><p>Body text</p></body></html>"
        mock_response = httpx.Response(
            200, text=html, request=httpx.Request("GET", "http://example.com")
        )

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get = AsyncMock(return_value=mock_response)

        loader = UrlLoader(client=mock_client)
        doc = await loader.load("http://example.com")

        assert "Title" in doc.content
        assert "Body text" in doc.content
        assert doc.file_type == FileType.url
        assert doc.metadata == {"url": "http://example.com"}

    @pytest.mark.asyncio
    async def test_accepts_shared_client(self) -> None:
        html = "<p>Hello</p>"
        mock_response = httpx.Response(
            200, text=html, request=httpx.Request("GET", "http://x.com")
        )

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get = AsyncMock(return_value=mock_response)

        loader = UrlLoader(client=mock_client)
        doc = await loader.load("http://x.com")

        mock_client.get.assert_awaited_once_with("http://x.com")
        assert doc.content == "Hello"


class TestLoaderRegistry:
    def test_get_loader_returns_correct_type(self) -> None:
        registry = LoaderRegistry()
        registry.register(PdfLoader())
        registry.register(MarkdownLoader())

        assert isinstance(registry.get_loader("report.pdf"), PdfLoader)
        assert isinstance(registry.get_loader("notes.md"), MarkdownLoader)

    def test_get_loader_raises_for_unknown(self) -> None:
        registry = LoaderRegistry()
        registry.register(PdfLoader())

        with pytest.raises(LoaderError, match="No loader supports"):
            registry.get_loader("data.csv")

    def test_supports(self) -> None:
        registry = LoaderRegistry()
        registry.register(PdfLoader())

        assert registry.supports("file.pdf") is True
        assert registry.supports("file.csv") is False

    def test_create_default_registry(self) -> None:
        registry = create_default_registry()

        assert registry.supports("file.pdf")
        assert registry.supports("file.docx")
        assert registry.supports("file.md")
        assert registry.supports("file.txt")
        assert registry.supports("http://example.com")

    def test_default_registry_loader_types(self) -> None:
        registry = create_default_registry()

        assert isinstance(registry.get_loader("x.pdf"), PdfLoader)
        assert isinstance(registry.get_loader("x.docx"), DocxLoader)
        assert isinstance(registry.get_loader("x.md"), MarkdownLoader)
        assert isinstance(registry.get_loader("https://x.com"), UrlLoader)
