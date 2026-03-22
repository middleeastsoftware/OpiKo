"""Tests for adjacent chunk merging."""

from __future__ import annotations

import uuid

import pytest

from opiko.refine.filters.merge import AdjacentMerger
from tests.unit.refine.conftest import make_enriched_result


class TestAdjacentMerger:
    """Verify merging of adjacent chunks from the same document."""

    def test_adjacent_chunks_merged(self) -> None:
        """Chunks with consecutive indices are merged into one."""
        doc_id = uuid.uuid4()
        c1 = make_enriched_result(
            document_id=doc_id, chunk_index=0, content="First.", score=0.8
        )
        c2 = make_enriched_result(
            document_id=doc_id, chunk_index=1, content="Second.", score=0.9
        )

        merger = AdjacentMerger(max_distance=1)
        result = merger([c1, c2])

        assert len(result) == 1
        assert "First." in result[0].content
        assert "Second." in result[0].content
        # The merged chunk uses the best score
        assert result[0].score == 0.9
        # Chunk index is from the first chunk in the group
        assert result[0].chunk_index == 0

    def test_non_adjacent_not_merged(self) -> None:
        """Chunks with gap > max_distance remain separate."""
        doc_id = uuid.uuid4()
        c1 = make_enriched_result(
            document_id=doc_id, chunk_index=0, content="A.", score=0.8
        )
        c2 = make_enriched_result(
            document_id=doc_id, chunk_index=5, content="B.", score=0.7
        )

        merger = AdjacentMerger(max_distance=1)
        result = merger([c1, c2])

        assert len(result) == 2

    def test_cross_doc_isolation(self) -> None:
        """Adjacent indices from different documents are NOT merged."""
        doc1 = uuid.uuid4()
        doc2 = uuid.uuid4()
        c1 = make_enriched_result(
            document_id=doc1, chunk_index=0, content="Doc1.", score=0.8
        )
        c2 = make_enriched_result(
            document_id=doc2, chunk_index=1, content="Doc2.", score=0.9
        )

        merger = AdjacentMerger(max_distance=1)
        result = merger([c1, c2])

        assert len(result) == 2

    def test_single_chunk_passthrough(self) -> None:
        """A single chunk passes through unchanged."""
        c = make_enriched_result(content="Only one.")
        merger = AdjacentMerger()
        result = merger([c])

        assert len(result) == 1
        assert result[0].content == "Only one."

    def test_empty_list(self) -> None:
        """Empty input returns empty output."""
        merger = AdjacentMerger()
        assert merger([]) == []

    def test_max_distance_2(self) -> None:
        """max_distance=2 merges chunks with gap of 2."""
        doc_id = uuid.uuid4()
        c1 = make_enriched_result(
            document_id=doc_id, chunk_index=0, content="A.", score=0.7
        )
        c2 = make_enriched_result(
            document_id=doc_id, chunk_index=2, content="B.", score=0.9
        )
        c3 = make_enriched_result(
            document_id=doc_id, chunk_index=5, content="C.", score=0.6
        )

        merger = AdjacentMerger(max_distance=2)
        result = merger([c1, c2, c3])

        assert len(result) == 2
        # c1 and c2 merged (distance=2 <= max_distance=2)
        merged = [r for r in result if "A." in r.content and "B." in r.content]
        assert len(merged) == 1
