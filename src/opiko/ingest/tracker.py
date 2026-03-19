"""Change tracker for file watcher — detects new, modified, and deleted files."""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path

from loguru import logger

from opiko.ingest.loaders.registry import LoaderRegistry
from opiko.ingest.repositories.pg_document import PgDocumentRepo


class ChangeTracker:
    """Tracks file content hashes against PostgreSQL records.

    Bootstraps from the documents table on startup and compares
    filesystem state to detect new, modified, and deleted files.
    """

    def __init__(
        self,
        doc_repo: PgDocumentRepo,
        registry: LoaderRegistry,
    ) -> None:
        self._doc_repo = doc_repo
        self._registry = registry
        self._hashes: dict[str, str] = {}

    async def bootstrap(self) -> None:
        """Load all known document hashes from PostgreSQL."""
        limit = 10_000
        docs = await self._doc_repo.list(limit=limit)
        self._hashes = {doc.source: doc.content_hash for doc in docs}
        if len(docs) == limit:
            logger.warning(
                "Bootstrap reached limit ({limit}); some documents may not be tracked",
                limit=limit,
            )
        logger.info(
            "ChangeTracker bootstrapped with {count} documents",
            count=len(self._hashes),
        )

    async def detect_initial_changes(
        self,
        watch_dir: Path,
    ) -> tuple[list[str], list[str], list[str]]:
        """Scan watch_dir and compare against PG state.

        Returns:
            Tuple of (new_files, modified_files, deleted_sources).
        """
        new: list[str] = []
        modified: list[str] = []

        fs_sources: set[str] = set()
        for child in sorted(watch_dir.rglob("*")):
            if not child.is_file():
                continue
            source = str(child)
            if not self._registry.supports(source):
                continue

            fs_sources.add(source)
            content_hash = await self.compute_file_hash(child)

            known_hash = self._hashes.get(source)
            if known_hash is None:
                new.append(source)
            elif known_hash != content_hash:
                modified.append(source)

        deleted = [
            src
            for src in self._hashes
            if src not in fs_sources and src.startswith(str(watch_dir))
        ]

        return new, modified, deleted

    def is_known(self, source: str) -> bool:
        """Check if a source is tracked."""
        return source in self._hashes

    def update_hash(self, source: str, content_hash: str) -> None:
        """Update the tracked hash for a source."""
        self._hashes[source] = content_hash

    def remove(self, source: str) -> None:
        """Remove a source from tracking."""
        self._hashes.pop(source, None)

    @staticmethod
    async def compute_file_hash(path: Path) -> str:
        """Compute SHA-256 hash of file content (non-blocking)."""

        def _hash() -> str:
            h = hashlib.sha256()
            with path.open("rb") as f:
                for block in iter(lambda: f.read(8192), b""):
                    h.update(block)
            return h.hexdigest()

        return await asyncio.to_thread(_hash)
