"""Abstract base class for document loaders."""

from __future__ import annotations

import abc
import hashlib
import uuid
from datetime import UTC, datetime

from opiko.ingest.db.pg_models import DocumentStatus, FileType
from opiko.ingest.models import Document


class BaseLoader(abc.ABC):
    """Abstract interface for loading documents from various sources."""

    @abc.abstractmethod
    async def load(self, source: str) -> Document:
        """Load a document from the given source path or URI.

        Args:
            source: File path, URL, or cloud URI to load.

        Returns:
            A Document with content, metadata, and content hash populated.

        Raises:
            LoaderError: If the source cannot be read or parsed.
        """
        ...

    @abc.abstractmethod
    def supports(self, source: str) -> bool:
        """Check whether this loader can handle the given source.

        Args:
            source: File path, URL, or cloud URI to check.

        Returns:
            True if this loader can process the source.
        """
        ...

    @staticmethod
    def _compute_hash(content: str) -> str:
        """Return the SHA-256 hex digest of *content*."""
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def _build_document(
        self,
        source: str,
        content: str,
        file_type: FileType,
        *,
        metadata: dict[str, object] | None = None,
        raw_bytes: bytes | None = None,
    ) -> Document:
        """Build a Document with generated id, hash, and timestamps."""
        now = datetime.now(UTC)
        return Document(
            id=uuid.uuid4(),
            source=source,
            content=content,
            file_type=file_type,
            content_hash=self._compute_hash(content),
            metadata=metadata or {},
            status=DocumentStatus.pending,
            raw_bytes=raw_bytes,
            created_at=now,
            updated_at=now,
        )
