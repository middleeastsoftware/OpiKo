"""Document loaders for various file formats."""

from opiko.ingest.loaders.base import BaseLoader
from opiko.ingest.loaders.docx import DocxLoader
from opiko.ingest.loaders.markdown import MarkdownLoader
from opiko.ingest.loaders.pdf import PdfLoader
from opiko.ingest.loaders.registry import LoaderRegistry, create_default_registry
from opiko.ingest.loaders.url import UrlLoader

__all__ = [
    "BaseLoader",
    "DocxLoader",
    "LoaderRegistry",
    "MarkdownLoader",
    "PdfLoader",
    "UrlLoader",
    "create_default_registry",
]
