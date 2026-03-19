"""File watcher — monitors directories for changes and triggers ingestion."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

from loguru import logger

from opiko.ingest.coordinator import StoreCoordinator
from opiko.ingest.loaders.registry import LoaderRegistry
from opiko.ingest.models import SourceProfile
from opiko.ingest.pipeline import IngestPipeline
from opiko.ingest.repositories.pg_document import PgDocumentRepo
from opiko.ingest.tracker import ChangeTracker
from opiko.shared.config import OpiKoSettings
from opiko.shared.exceptions import WatcherError


class FileWatcher:
    """Watches a directory for file changes and processes them.

    Uses watchfiles for native async, Rust-based filesystem monitoring.
    Handles created, modified, and deleted events with debouncing.
    """

    def __init__(
        self,
        watch_dir: str,
        pipeline: IngestPipeline,
        coordinator: StoreCoordinator,
        doc_repo: PgDocumentRepo,
        tracker: ChangeTracker,
        registry: LoaderRegistry,
        profile: SourceProfile | None,
        settings: OpiKoSettings,
        collection: str = "default",
    ) -> None:
        self._watch_dir = Path(watch_dir).resolve()
        self._pipeline = pipeline
        self._coordinator = coordinator
        self._doc_repo = doc_repo
        self._tracker = tracker
        self._registry = registry
        self._profile = profile
        self._settings = settings
        self._collection = collection
        self._shutdown_event = asyncio.Event()
        self._in_progress: set[str] = set()
        self._debounce: dict[str, float] = {}

    async def start(self, *, initial_scan: bool = True) -> None:
        """Start watching. Runs initial scan then enters watch loop."""
        if not self._watch_dir.is_dir():
            msg = f"Watch directory does not exist: {self._watch_dir}"
            raise WatcherError(msg)

        await self._tracker.bootstrap()

        if initial_scan:
            await self._run_initial_scan()

        await self._watch_loop()

    async def _run_initial_scan(self) -> None:
        """Process changes that occurred while watcher was offline."""
        logger.info(
            "Running initial scan of {dir}",
            dir=self._watch_dir,
        )
        new, modified, deleted = await self._tracker.detect_initial_changes(
            self._watch_dir,
        )

        logger.info(
            "Initial scan: {new} new, {mod} modified, {del_} deleted",
            new=len(new),
            mod=len(modified),
            del_=len(deleted),
        )

        for source in deleted:
            await self._handle_deleted(source)

        for source in modified:
            await self._handle_modified(source)

        for source in new:
            await self._handle_created(source)

    async def _watch_loop(self) -> None:
        """Main watch loop using watchfiles."""
        try:
            from watchfiles import Change, awatch
        except ImportError as exc:
            msg = (
                "watchfiles is required for file watching. "
                "Install with: uv add watchfiles"
            )
            raise WatcherError(msg) from exc

        logger.info(
            "Watching {dir} for changes...",
            dir=self._watch_dir,
        )

        async for changes in awatch(
            self._watch_dir,
            stop_event=self._shutdown_event,
            poll_delay_ms=self._settings.watch_poll_delay_ms,
        ):
            for change_type, path_str in changes:
                path = Path(path_str)
                source = str(path)

                if not self._should_process(source):
                    continue

                try:
                    if change_type == Change.added:
                        await self._handle_created(source)
                    elif change_type == Change.modified:
                        await self._handle_modified(source)
                    elif change_type == Change.deleted:
                        await self._handle_deleted(source)
                except Exception:
                    logger.error(
                        "Error handling {change} for {path}",
                        change=change_type.name,
                        path=source,
                        exc_info=True,
                    )

    async def _handle_created(self, source: str) -> None:
        """Handle a new file — run ingest pipeline."""
        if source in self._in_progress:
            return
        self._in_progress.add(source)
        try:
            logger.info("New file detected: {source}", source=source)
            report = await self._pipeline.run(
                source,
                self._profile,
                collection=self._collection,
            )
            if report.job.succeeded > 0:
                path = Path(source)
                content_hash = await self._tracker.compute_file_hash(path)
                self._tracker.update_hash(source, content_hash)
                logger.info(
                    "Ingested new file: {source}",
                    source=source,
                )
        finally:
            self._in_progress.discard(source)

    async def _handle_modified(self, source: str) -> None:
        """Handle a modified file — delete old data and re-ingest."""
        if source in self._in_progress:
            return
        self._in_progress.add(source)
        try:
            logger.info(
                "Modified file detected: {source}",
                source=source,
            )
            doc = await self._doc_repo.get_by_source(source)
            if doc is not None:
                await self._coordinator.delete_document(doc.id)
                self._tracker.remove(source)

            report = await self._pipeline.run(
                source,
                self._profile,
                collection=self._collection,
            )
            if report.job.succeeded > 0:
                path = Path(source)
                content_hash = await self._tracker.compute_file_hash(path)
                self._tracker.update_hash(source, content_hash)
                logger.info(
                    "Re-ingested modified file: {source}",
                    source=source,
                )
        finally:
            self._in_progress.discard(source)

    async def _handle_deleted(self, source: str) -> None:
        """Handle a deleted file — remove from all stores."""
        logger.info(
            "Deleted file detected: {source}",
            source=source,
        )
        doc = await self._doc_repo.get_by_source(source)
        if doc is not None:
            await self._coordinator.delete_document(doc.id)
            logger.info(
                "Removed document for deleted file: {source}",
                source=source,
            )
        self._tracker.remove(source)

    def _should_process(self, source: str) -> bool:
        """Check debounce and file type support."""
        if not self._registry.supports(source):
            return False

        now = time.monotonic()
        # Prune old entries to prevent unbounded growth
        cutoff = now - (self._settings.watch_debounce_seconds * 10)
        if len(self._debounce) > 1000:
            self._debounce = {k: v for k, v in self._debounce.items() if v > cutoff}
        last = self._debounce.get(source, 0.0)
        if now - last < self._settings.watch_debounce_seconds:
            return False
        self._debounce[source] = now
        return True

    async def stop(self) -> None:
        """Signal graceful shutdown."""
        logger.info("Stopping file watcher...")
        self._shutdown_event.set()
