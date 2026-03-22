"""Tests for FileWatcher."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from opiko.ingest.watcher import FileWatcher
from opiko.shared.config import OpiKoSettings
from opiko.shared.exceptions import WatcherError


def _make_settings() -> OpiKoSettings:
    return OpiKoSettings(
        pg_password="test",
        watch_debounce_seconds=0.0,
    )


def _make_watcher(
    watch_dir: str,
    **overrides: object,
) -> FileWatcher:
    defaults = {
        "pipeline": AsyncMock(),
        "coordinator": AsyncMock(),
        "doc_repo": AsyncMock(),
        "tracker": AsyncMock(),
        "registry": MagicMock(),
        "profile": None,
        "settings": _make_settings(),
    }
    defaults.update(overrides)
    return FileWatcher(
        watch_dir=watch_dir,
        **defaults,  # type: ignore[arg-type]
    )


class TestFileWatcher:
    @pytest.mark.asyncio
    async def test_start_raises_on_invalid_dir(self) -> None:
        watcher = _make_watcher("/nonexistent/path")
        with pytest.raises(WatcherError, match="does not exist"):
            await watcher.start()

    @pytest.mark.asyncio
    async def test_handle_created(self, tmp_path: Path) -> None:
        pipeline = AsyncMock()
        pipeline.run = AsyncMock(
            return_value=MagicMock(job=MagicMock(succeeded=1)),
        )
        tracker = AsyncMock()
        tracker._compute_file_hash = MagicMock(
            return_value="h" * 64,
        )
        tracker.update_hash = MagicMock()
        tracker.remove = MagicMock()

        watcher = _make_watcher(
            str(tmp_path),
            pipeline=pipeline,
            tracker=tracker,
        )

        source = str(tmp_path / "test.md")
        (tmp_path / "test.md").write_text("content")
        await watcher._handle_created(source)

        pipeline.run.assert_awaited_once()
        tracker.update_hash.assert_called_once()

    @pytest.mark.asyncio
    async def test_handle_deleted(self, tmp_path: Path) -> None:
        doc = MagicMock(id="doc-id")
        doc_repo = AsyncMock()
        doc_repo.get_by_source = AsyncMock(return_value=doc)
        coordinator = AsyncMock()
        tracker = AsyncMock()
        tracker.update_hash = MagicMock()
        tracker.remove = MagicMock()

        watcher = _make_watcher(
            str(tmp_path),
            doc_repo=doc_repo,
            coordinator=coordinator,
            tracker=tracker,
        )

        await watcher._handle_deleted(str(tmp_path / "gone.md"))

        coordinator.delete_document.assert_awaited_once_with("doc-id")
        tracker.remove.assert_called_once()

    @pytest.mark.asyncio
    async def test_handle_deleted_unknown_file(
        self,
        tmp_path: Path,
    ) -> None:
        doc_repo = AsyncMock()
        doc_repo.get_by_source = AsyncMock(return_value=None)
        coordinator = AsyncMock()
        tracker = AsyncMock()
        tracker.update_hash = MagicMock()
        tracker.remove = MagicMock()

        watcher = _make_watcher(
            str(tmp_path),
            doc_repo=doc_repo,
            coordinator=coordinator,
            tracker=tracker,
        )

        await watcher._handle_deleted(str(tmp_path / "nope.md"))

        coordinator.delete_document.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_handle_modified(self, tmp_path: Path) -> None:
        doc = MagicMock(id="doc-id")
        doc_repo = AsyncMock()
        doc_repo.get_by_source = AsyncMock(return_value=doc)
        coordinator = AsyncMock()
        pipeline = AsyncMock()
        pipeline.run = AsyncMock(
            return_value=MagicMock(job=MagicMock(succeeded=1)),
        )
        tracker = AsyncMock()
        tracker._compute_file_hash = MagicMock(
            return_value="h" * 64,
        )
        tracker.update_hash = MagicMock()
        tracker.remove = MagicMock()

        watcher = _make_watcher(
            str(tmp_path),
            doc_repo=doc_repo,
            coordinator=coordinator,
            pipeline=pipeline,
            tracker=tracker,
        )

        source = str(tmp_path / "mod.md")
        (tmp_path / "mod.md").write_text("new content")
        await watcher._handle_modified(source)

        coordinator.delete_document.assert_awaited_once()
        pipeline.run.assert_awaited_once()

    def test_should_process_respects_registry(
        self,
        tmp_path: Path,
    ) -> None:
        registry = MagicMock()
        registry.supports = MagicMock(return_value=False)

        watcher = _make_watcher(
            str(tmp_path),
            registry=registry,
        )
        assert not watcher._should_process("file.xyz")

    def test_should_process_debounce(
        self,
        tmp_path: Path,
    ) -> None:
        settings = OpiKoSettings(
            pg_password="test",
            watch_debounce_seconds=999.0,
        )
        registry = MagicMock()
        registry.supports = MagicMock(return_value=True)

        watcher = _make_watcher(
            str(tmp_path),
            registry=registry,
            settings=settings,
        )

        # First call should pass
        assert watcher._should_process("file.md")
        # Second call within debounce should not
        assert not watcher._should_process("file.md")

    @pytest.mark.asyncio
    async def test_stop_sets_shutdown_event(
        self,
        tmp_path: Path,
    ) -> None:
        watcher = _make_watcher(str(tmp_path))
        assert not watcher._shutdown_event.is_set()
        await watcher.stop()
        assert watcher._shutdown_event.is_set()

    @pytest.mark.asyncio
    async def test_concurrent_processing_prevention(
        self,
        tmp_path: Path,
    ) -> None:
        pipeline = AsyncMock()
        pipeline.run = AsyncMock(
            return_value=MagicMock(job=MagicMock(succeeded=1)),
        )
        tracker = AsyncMock()
        tracker._compute_file_hash = MagicMock(
            return_value="h" * 64,
        )

        watcher = _make_watcher(
            str(tmp_path),
            pipeline=pipeline,
            tracker=tracker,
        )

        source = str(tmp_path / "test.md")
        (tmp_path / "test.md").write_text("content")

        # Simulate in-progress
        watcher._in_progress.add(source)
        await watcher._handle_created(source)

        # Pipeline should NOT be called
        pipeline.run.assert_not_awaited()
