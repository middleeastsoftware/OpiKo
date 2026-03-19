"""Tests for ChangeTracker."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from opiko.ingest.models import Document
from opiko.ingest.tracker import ChangeTracker


def _make_doc(
    source: str,
    content_hash: str = "a" * 64,
) -> Document:
    return Document(
        id=uuid.uuid4(),
        source=source,
        content="test",
        file_type="markdown",
        content_hash=content_hash,
        status="completed",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


class TestChangeTracker:
    @pytest.mark.asyncio
    async def test_bootstrap_loads_documents(self) -> None:
        docs = [
            _make_doc("/data/a.md"),
            _make_doc("/data/b.md"),
        ]
        doc_repo = AsyncMock()
        doc_repo.list = AsyncMock(return_value=docs)
        registry = MagicMock()

        tracker = ChangeTracker(doc_repo, registry)
        await tracker.bootstrap()

        assert tracker.is_known("/data/a.md")
        assert tracker.is_known("/data/b.md")
        assert not tracker.is_known("/data/c.md")

    def test_update_and_remove_hash(self) -> None:
        doc_repo = AsyncMock()
        registry = MagicMock()
        tracker = ChangeTracker(doc_repo, registry)

        tracker.update_hash("/data/x.md", "h" * 64)
        assert tracker.is_known("/data/x.md")

        tracker.remove("/data/x.md")
        assert not tracker.is_known("/data/x.md")

    @pytest.mark.asyncio
    async def test_detect_initial_changes(
        self,
        tmp_path: Path,
    ) -> None:
        # Set up filesystem
        (tmp_path / "new.md").write_text("new content")
        (tmp_path / "existing.md").write_text("modified")

        # Set up tracker with one known doc
        doc_repo = AsyncMock()
        doc_repo.list = AsyncMock(
            return_value=[
                _make_doc(
                    str(tmp_path / "existing.md"),
                    content_hash="old" + "0" * 61,
                ),
                _make_doc(
                    str(tmp_path / "deleted.md"),
                    content_hash="d" * 64,
                ),
            ]
        )

        registry = MagicMock()
        registry.supports = MagicMock(return_value=True)

        tracker = ChangeTracker(doc_repo, registry)
        await tracker.bootstrap()

        new, modified, deleted = await tracker.detect_initial_changes(tmp_path)

        assert str(tmp_path / "new.md") in new
        assert str(tmp_path / "existing.md") in modified
        assert str(tmp_path / "deleted.md") in deleted

    @pytest.mark.asyncio
    async def test_compute_file_hash(self, tmp_path: Path) -> None:
        f = tmp_path / "test.txt"
        f.write_text("hello")
        h = await ChangeTracker.compute_file_hash(f)
        assert len(h) == 64
        # Same content same hash
        assert await ChangeTracker.compute_file_hash(f) == h
