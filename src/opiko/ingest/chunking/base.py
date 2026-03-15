"""Abstract base class for document chunkers."""

from __future__ import annotations

import abc

from opiko.ingest.models import Chunk, Document


class BaseChunker(abc.ABC):
    """Abstract interface for splitting documents into chunks."""

    @abc.abstractmethod
    async def chunk(self, doc: Document) -> list[Chunk]:
        """Split a document into a list of text chunks.

        Args:
            doc: The document to split.

        Returns:
            Ordered list of Chunk models with content and positional metadata.

        Raises:
            ChunkerError: If the document cannot be chunked.
        """
        ...
