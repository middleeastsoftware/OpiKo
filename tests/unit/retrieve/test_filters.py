"""Tests for FilterBuilder."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from opiko.retrieve.filters import FilterBuilder
from opiko.retrieve.models import SearchFilters


def _make_filter_builder(
    pg_ids: list[uuid.UUID] | None = None,
    mongo_results: list[dict] | None = None,
) -> FilterBuilder:
    doc_repo = AsyncMock()
    if pg_ids is not None:
        doc_repo.get_ids_by_filters = AsyncMock(return_value=pg_ids)

    metadata_repo = AsyncMock()
    if mongo_results is not None:
        metadata_repo.search_by_tags = AsyncMock(return_value=mongo_results)

    return FilterBuilder(doc_repo, metadata_repo)


class TestFilterBuilder:
    @pytest.mark.asyncio
    async def test_none_filters_returns_none(self) -> None:
        fb = _make_filter_builder()
        result = await fb.build(None)
        assert result is None

    @pytest.mark.asyncio
    async def test_empty_filters_returns_none(self) -> None:
        fb = _make_filter_builder()
        result = await fb.build(SearchFilters())
        assert result is None

    @pytest.mark.asyncio
    async def test_source_filter_returns_doc_ids(self) -> None:
        doc_id = uuid.uuid4()
        fb = _make_filter_builder(pg_ids=[doc_id])
        result = await fb.build(SearchFilters(source="/path/to/docs"))
        assert result is not None
        assert str(doc_id) in result["document_ids"]

    @pytest.mark.asyncio
    async def test_file_type_filter(self) -> None:
        doc_id = uuid.uuid4()
        fb = _make_filter_builder(pg_ids=[doc_id])
        result = await fb.build(SearchFilters(file_type="pdf"))
        assert result is not None
        assert len(result["document_ids"]) == 1

    @pytest.mark.asyncio
    async def test_date_range_filter(self) -> None:
        doc_id = uuid.uuid4()
        fb = _make_filter_builder(pg_ids=[doc_id])
        result = await fb.build(
            SearchFilters(
                date_from=datetime(2026, 1, 1, tzinfo=UTC),
                date_to=datetime(2026, 12, 31, tzinfo=UTC),
            )
        )
        assert result is not None
        assert len(result["document_ids"]) == 1

    @pytest.mark.asyncio
    async def test_empty_pg_result_returns_empty_list(self) -> None:
        fb = _make_filter_builder(pg_ids=[])
        result = await fb.build(SearchFilters(source="/nonexistent"))
        assert result is not None
        assert result["document_ids"] == []

    @pytest.mark.asyncio
    async def test_tag_filter(self) -> None:
        doc_id = uuid.uuid4()
        fb = _make_filter_builder(
            mongo_results=[{"document_id": str(doc_id)}],
        )
        result = await fb.build(SearchFilters(custom_tags=["legal"]))
        assert result is not None
        assert str(doc_id) in result["document_ids"]

    @pytest.mark.asyncio
    async def test_combined_pg_and_mongo_intersects(self) -> None:
        shared_id = uuid.uuid4()
        pg_only = uuid.uuid4()

        doc_repo = AsyncMock()
        doc_repo.get_ids_by_filters = AsyncMock(
            return_value=[shared_id, pg_only],
        )
        metadata_repo = AsyncMock()
        metadata_repo.search_by_tags = AsyncMock(
            return_value=[{"document_id": str(shared_id)}],
        )

        fb = FilterBuilder(doc_repo, metadata_repo)
        result = await fb.build(
            SearchFilters(source="/docs", custom_tags=["legal"]),
        )
        assert result is not None
        assert str(shared_id) in result["document_ids"]
        assert str(pg_only) not in result["document_ids"]

    @pytest.mark.asyncio
    async def test_empty_intersection(self) -> None:
        id1 = uuid.uuid4()
        id2 = uuid.uuid4()

        doc_repo = AsyncMock()
        doc_repo.get_ids_by_filters = AsyncMock(return_value=[id1])
        metadata_repo = AsyncMock()
        metadata_repo.search_by_tags = AsyncMock(
            return_value=[{"document_id": str(id2)}],
        )

        fb = FilterBuilder(doc_repo, metadata_repo)
        result = await fb.build(
            SearchFilters(source="/docs", custom_tags=["other"]),
        )
        assert result is not None
        assert result["document_ids"] == []
