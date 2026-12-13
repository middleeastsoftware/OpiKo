"""Tests for parent content expansion in ResultHydrator."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from opiko.retrieve.hydrator import ResultHydrator


def _make_pg_row(
    chunk_id: uuid.UUID,
    doc_id: uuid.UUID,
    idx: int = 0,
    parent_id: uuid.UUID | None = None,
) -> dict:
    return {
        "id": chunk_id,
        "document_id": doc_id,
        "content": f"chunk content {idx}",
        "chunk_index": idx,
        "section_title": None,
        "page_number": None,
        "content_hash": "c" * 64,
        "parent_id": parent_id,
        "source": "/docs/test.pdf",
        "file_type": "pdf",
    }


def _make_settings(parent_expansion: bool = False) -> MagicMock:
    settings = MagicMock()
    settings.retrieve_parent_expansion = parent_expansion
    return settings


class TestParentExpansionDisabled:
    """Tests that parent expansion does nothing when disabled."""

    @pytest.mark.asyncio
    async def test_no_expansion_when_disabled(self) -> None:
        """Results should not have parent_content when expansion is off."""
        cid = uuid.uuid4()
        doc_id = uuid.uuid4()
        parent_id = uuid.uuid4()

        chunk_repo = AsyncMock()
        chunk_repo.get_by_ids_with_documents = AsyncMock(
            return_value=[_make_pg_row(cid, doc_id, parent_id=parent_id)],
        )

        enrichment_repo = AsyncMock()
        enrichment_repo.get_by_chunk_ids = AsyncMock(return_value={})

        settings = _make_settings(parent_expansion=False)
        hydrator = ResultHydrator(chunk_repo, enrichment_repo, settings=settings)
        results = await hydrator.hydrate([(cid, 0.9)])

        assert len(results) == 1
        assert results[0].parent_content is None
        # get_parents should not be called
        chunk_repo.get_parents.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_no_expansion_when_settings_none(self) -> None:
        """Results should not have parent_content when no settings provided."""
        cid = uuid.uuid4()
        doc_id = uuid.uuid4()
        parent_id = uuid.uuid4()

        chunk_repo = AsyncMock()
        chunk_repo.get_by_ids_with_documents = AsyncMock(
            return_value=[_make_pg_row(cid, doc_id, parent_id=parent_id)],
        )

        enrichment_repo = AsyncMock()
        enrichment_repo.get_by_chunk_ids = AsyncMock(return_value={})

        hydrator = ResultHydrator(chunk_repo, enrichment_repo, settings=None)
        results = await hydrator.hydrate([(cid, 0.9)])

        assert len(results) == 1
        assert results[0].parent_content is None


class TestParentExpansionEnabled:
    """Tests for parent content expansion when enabled."""

    @pytest.mark.asyncio
    async def test_attaches_parent_content(self) -> None:
        """Child chunks should get their parent's content attached."""
        parent_id = uuid.uuid4()
        child_id = uuid.uuid4()
        doc_id = uuid.uuid4()

        chunk_repo = AsyncMock()
        chunk_repo.get_by_ids_with_documents = AsyncMock(
            return_value=[_make_pg_row(child_id, doc_id, parent_id=parent_id)],
        )
        chunk_repo.get_parents = AsyncMock(
            return_value={parent_id: "Full parent context content"},
        )

        enrichment_repo = AsyncMock()
        enrichment_repo.get_by_chunk_ids = AsyncMock(return_value={})

        settings = _make_settings(parent_expansion=True)
        hydrator = ResultHydrator(chunk_repo, enrichment_repo, settings=settings)
        results = await hydrator.hydrate([(child_id, 0.9)])

        assert len(results) == 1
        assert results[0].parent_content == "Full parent context content"
        chunk_repo.get_parents.assert_awaited_once_with([parent_id])

    @pytest.mark.asyncio
    async def test_no_parent_content_for_root_chunks(self) -> None:
        """Chunks without a parent_id should have parent_content=None."""
        cid = uuid.uuid4()
        doc_id = uuid.uuid4()

        chunk_repo = AsyncMock()
        chunk_repo.get_by_ids_with_documents = AsyncMock(
            return_value=[_make_pg_row(cid, doc_id, parent_id=None)],
        )

        enrichment_repo = AsyncMock()
        enrichment_repo.get_by_chunk_ids = AsyncMock(return_value={})

        settings = _make_settings(parent_expansion=True)
        hydrator = ResultHydrator(chunk_repo, enrichment_repo, settings=settings)
        results = await hydrator.hydrate([(cid, 0.9)])

        assert len(results) == 1
        assert results[0].parent_content is None
        # No parent_ids to look up
        chunk_repo.get_parents.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_mixed_parent_and_orphan_chunks(self) -> None:
        """Mix of chunks with and without parents handles correctly."""
        parent_id = uuid.uuid4()
        child_id = uuid.uuid4()
        orphan_id = uuid.uuid4()
        doc_id = uuid.uuid4()

        chunk_repo = AsyncMock()
        chunk_repo.get_by_ids_with_documents = AsyncMock(
            return_value=[
                _make_pg_row(child_id, doc_id, 0, parent_id=parent_id),
                _make_pg_row(orphan_id, doc_id, 1, parent_id=None),
            ],
        )
        chunk_repo.get_parents = AsyncMock(
            return_value={parent_id: "Parent text"},
        )

        enrichment_repo = AsyncMock()
        enrichment_repo.get_by_chunk_ids = AsyncMock(return_value={})

        settings = _make_settings(parent_expansion=True)
        hydrator = ResultHydrator(chunk_repo, enrichment_repo, settings=settings)
        results = await hydrator.hydrate(
            [
                (child_id, 0.95),
                (orphan_id, 0.85),
            ]
        )

        assert len(results) == 2
        assert results[0].parent_content == "Parent text"
        assert results[1].parent_content is None

    @pytest.mark.asyncio
    async def test_multiple_children_same_parent(self) -> None:
        """Multiple children sharing the same parent get the same content."""
        parent_id = uuid.uuid4()
        child1_id = uuid.uuid4()
        child2_id = uuid.uuid4()
        doc_id = uuid.uuid4()

        chunk_repo = AsyncMock()
        chunk_repo.get_by_ids_with_documents = AsyncMock(
            return_value=[
                _make_pg_row(child1_id, doc_id, 0, parent_id=parent_id),
                _make_pg_row(child2_id, doc_id, 1, parent_id=parent_id),
            ],
        )
        chunk_repo.get_parents = AsyncMock(
            return_value={parent_id: "Shared parent content"},
        )

        enrichment_repo = AsyncMock()
        enrichment_repo.get_by_chunk_ids = AsyncMock(return_value={})

        settings = _make_settings(parent_expansion=True)
        hydrator = ResultHydrator(chunk_repo, enrichment_repo, settings=settings)
        results = await hydrator.hydrate(
            [
                (child1_id, 0.9),
                (child2_id, 0.8),
            ]
        )

        assert len(results) == 2
        assert results[0].parent_content == "Shared parent content"
        assert results[1].parent_content == "Shared parent content"
        # get_parents called once with deduped parent_id
        chunk_repo.get_parents.assert_awaited_once()
        args = chunk_repo.get_parents.call_args[0][0]
        assert args == [parent_id]

    @pytest.mark.asyncio
    async def test_preserves_hit_order(self) -> None:
        """Parent expansion preserves the original hit order."""
        parent_id = uuid.uuid4()
        cids = [uuid.uuid4() for _ in range(3)]
        doc_id = uuid.uuid4()

        chunk_repo = AsyncMock()
        chunk_repo.get_by_ids_with_documents = AsyncMock(
            return_value=[
                _make_pg_row(cids[2], doc_id, 2, parent_id=parent_id),
                _make_pg_row(cids[0], doc_id, 0, parent_id=parent_id),
                _make_pg_row(cids[1], doc_id, 1, parent_id=None),
            ],
        )
        chunk_repo.get_parents = AsyncMock(
            return_value={parent_id: "Parent"},
        )

        enrichment_repo = AsyncMock()
        enrichment_repo.get_by_chunk_ids = AsyncMock(return_value={})

        settings = _make_settings(parent_expansion=True)
        hydrator = ResultHydrator(chunk_repo, enrichment_repo, settings=settings)
        hits = [(cids[0], 0.9), (cids[1], 0.8), (cids[2], 0.7)]
        results = await hydrator.hydrate(hits)

        assert [r.chunk_id for r in results] == cids

    @pytest.mark.asyncio
    async def test_empty_hits_with_expansion(self) -> None:
        """Empty hits returns empty even with expansion enabled."""
        chunk_repo = AsyncMock()
        enrichment_repo = AsyncMock()

        settings = _make_settings(parent_expansion=True)
        hydrator = ResultHydrator(chunk_repo, enrichment_repo, settings=settings)
        results = await hydrator.hydrate([])

        assert results == []
        chunk_repo.get_by_ids_with_documents.assert_not_awaited()
