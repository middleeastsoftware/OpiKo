"""Loader registry for automatic format detection."""

from __future__ import annotations

from opiko.ingest.loaders.base import BaseLoader
from opiko.shared.exceptions import LoaderError


class LoaderRegistry:
    """Registry that maps sources to the correct loader."""

    def __init__(self) -> None:
        self._loaders: list[BaseLoader] = []

    def register(self, loader: BaseLoader) -> None:
        """Add a loader to the registry."""
        self._loaders.append(loader)

    def get_loader(self, source: str) -> BaseLoader:
        """Return the first loader that supports *source*."""
        for loader in self._loaders:
            if loader.supports(source):
                return loader
        msg = f"No loader supports source: {source}"
        raise LoaderError(msg)

    def supports(self, source: str) -> bool:
        """Return True if any registered loader supports *source*."""
        return any(loader.supports(source) for loader in self._loaders)


def create_default_registry() -> LoaderRegistry:
    """Create a registry with all built-in loaders."""
    from opiko.ingest.loaders.docx import DocxLoader
    from opiko.ingest.loaders.markdown import MarkdownLoader
    from opiko.ingest.loaders.pdf import PdfLoader
    from opiko.ingest.loaders.pptx import PptxLoader
    from opiko.ingest.loaders.xlsx import XlsxLoader
    from opiko.ingest.loaders.url import UrlLoader

    registry = LoaderRegistry()
    registry.register(PdfLoader())
    registry.register(DocxLoader())
    registry.register(PptxLoader())
    registry.register(XlsxLoader())
    registry.register(MarkdownLoader())
    registry.register(UrlLoader())

    try:
        from opiko.ingest.loaders.cloud import CloudLoader

        registry.register(CloudLoader(registry))
    except ImportError:
        pass

    return registry
