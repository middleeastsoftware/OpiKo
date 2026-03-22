"""Tests for ResultHydrator."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock

import pytest

from opiko.retrieve.hydrator import ResultHydrator


def _make_pg_row(
    chunk_id: uuid.UUID,
    doc_id: uuid.UUID,
    idx: int = 0,
) -> dict:
    return {
        "id": chunk_id,
        "document_id": doc_id,
        "content": f"chunk content {idx}",
        "chunk_index": idx,
        "section_title": None,
        "page_number": None,
        "content_hash": "c" * 64,
        "source": "/docs/test.pdf",
        "file_type": "pdf",
    }


class TestResultHydrator:
    @pytest.mark.asyncio
    async def test_empty_hits_returns_empty(self) -> None:
        chunk_repo = AsyncMock()
        enrichment_repo = AsyncMock()
        hydrator = ResultHydrator(chunk_repo, enrichment_repo)

        result = await hydrator.hydrate([])
        assert result == []
        chunk_repo.get_by_ids_with_documents.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_full_hydration(self) -> None:
        cid1 = uuid.uuid4()
        cid2 = uuid.uuid4()
        doc_id = uuid.uuid4()

        chunk_repo = AsyncMock()
        chunk_repo.get_by_ids_with_documents = AsyncMock(
            return_value=[
                _make_pg_row(cid1, doc_id, 0),
                _make_pg_row(cid2, doc_id, 1),
            ],
        )

        enrichment_repo = AsyncMock()
        enrichment_repo.get_by_chunk_ids = AsyncMock(
            return_value={
                str(cid1): {
                    "chunk_id": str(cid1),
                    "summary": "Summary of chunk 1",
                    "entities": ["Entity1"],
                    "keywords": ["keyword1"],
                },
                str(cid2): {
                    "chunk_id": str(cid2),
                    "summary": "Summary of chunk 2",
                },
            },
        )

        hydrator = ResultHydrator(chunk_repo, enrichment_repo)
        hits = [(cid1, 0.95), (cid2, 0.85)]
        results = await hydrator.hydrate(hits)

        assert len(results) == 2
        assert results[0].chunk_id == cid1
        assert results[0].score == 0.95
        assert results[0].content_hash == "c" * 64
        assert results[0].summary == "Summary of chunk 1"
        assert results[0].entities == ["Entity1"]
        assert results[1].chunk_id == cid2
        assert results[1].score == 0.85
        assert results[1].summary == "Summary of chunk 2"
        assert results[1].entities is None

    @pytest.mark.asyncio
    async def test_missing_enrichment_sets_none(self) -> None:
        cid = uuid.uuid4()
        doc_id = uuid.uuid4()

        chunk_repo = AsyncMock()
        chunk_repo.get_by_ids_with_documents = AsyncMock(
            return_value=[_make_pg_row(cid, doc_id)],
        )

        enrichment_repo = AsyncMock()
        enrichment_repo.get_by_chunk_ids = AsyncMock(return_value={})

        hydrator = ResultHydrator(chunk_repo, enrichment_repo)
        results = await hydrator.hydrate([(cid, 0.9)])

        assert len(results) == 1
        assert results[0].summary is None
        assert results[0].entities is None
        assert results[0].keywords is None

    @pytest.mark.asyncio
    async def test_missing_pg_chunk_skipped(self) -> None:
        cid_found = uuid.uuid4()
        cid_missing = uuid.uuid4()
        doc_id = uuid.uuid4()

        chunk_repo = AsyncMock()
        chunk_repo.get_by_ids_with_documents = AsyncMock(
            return_value=[_make_pg_row(cid_found, doc_id)],
        )

        enrichment_repo = AsyncMock()
        enrichment_repo.get_by_chunk_ids = AsyncMock(return_value={})

        hydrator = ResultHydrator(chunk_repo, enrichment_repo)
        results = await hydrator.hydrate(
            [
                (cid_missing, 0.95),
                (cid_found, 0.85),
            ]
        )

        assert len(results) == 1
        assert results[0].chunk_id == cid_found

    @pytest.mark.asyncio
    async def test_preserves_hit_order(self) -> None:
        cids = [uuid.uuid4() for _ in range(3)]
        doc_id = uuid.uuid4()

        chunk_repo = AsyncMock()
        chunk_repo.get_by_ids_with_documents = AsyncMock(
            return_value=[
                _make_pg_row(cids[2], doc_id, 2),
                _make_pg_row(cids[0], doc_id, 0),
                _make_pg_row(cids[1], doc_id, 1),
            ],
        )

        enrichment_repo = AsyncMock()
        enrichment_repo.get_by_chunk_ids = AsyncMock(return_value={})

        hydrator = ResultHydrator(chunk_repo, enrichment_repo)
        hits = [(cids[0], 0.9), (cids[1], 0.8), (cids[2], 0.7)]
        results = await hydrator.hydrate(hits)

        assert [r.chunk_id for r in results] == cids
