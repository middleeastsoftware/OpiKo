"""Unit tests for refine filters."""

from __future__ import annotations

from tests.unit.refine.conftest import make_enriched_result


class TestHashDedup:
    def test_removes_exact_duplicates_preserves_order(self) -> None:
        from opiko.refine.filters.dedup import HashDedup

        c1 = make_enriched_result(content_hash="hash_a", content="first")
        c2 = make_enriched_result(content_hash="hash_b", content="second")
        c3 = make_enriched_result(content_hash="hash_a", content="first dup")

        result = HashDedup()([c1, c2, c3])

        assert len(result) == 2
        assert result[0].content == "first"
        assert result[1].content == "second"

    def test_no_duplicates_unchanged(self) -> None:
        from opiko.refine.filters.dedup import HashDedup

        chunks = [
            make_enriched_result(content_hash=f"hash_{i}")
            for i in range(3)
        ]

        result = HashDedup()(chunks)

        assert len(result) == 3


class TestSemanticDedup:
    def test_above_threshold_keeps_higher_scored(self) -> None:
        from opiko.refine.filters.dedup import SemanticDedup

        # Nearly identical embeddings (cosine sim ~1.0)
        c1 = make_enriched_result(
            score=0.8, embedding=[1.0, 0.0, 0.0], content="low score"
        )
        c2 = make_enriched_result(
            score=0.95, embedding=[1.0, 0.001, 0.0], content="high score"
        )

        result = SemanticDedup(threshold=0.95)([c1, c2])

        assert len(result) == 1
        assert result[0].content == "high score"

    def test_below_threshold_keeps_both(self) -> None:
        from opiko.refine.filters.dedup import SemanticDedup

        c1 = make_enriched_result(score=0.8, embedding=[1.0, 0.0, 0.0])
        c2 = make_enriched_result(score=0.9, embedding=[0.0, 1.0, 0.0])

        result = SemanticDedup(threshold=0.95)([c1, c2])

        assert len(result) == 2

    def test_chunks_without_embeddings_pass_through(self) -> None:
        from opiko.refine.filters.dedup import SemanticDedup

        c1 = make_enriched_result(embedding=None, content="no emb 1")
        c2 = make_enriched_result(embedding=None, content="no emb 2")
        c3 = make_enriched_result(embedding=[1.0, 0.0, 0.0], content="has emb")

        result = SemanticDedup(threshold=0.95)([c1, c2, c3])

        assert len(result) == 3


class TestMinLengthFilter:
    def test_drops_short_chunks(self) -> None:
        from opiko.refine.filters.quality import MinLengthFilter

        c1 = make_enriched_result(content="short")          # 5 chars
        c2 = make_enriched_result(content="this is long enough content")  # 27 chars

        result = MinLengthFilter(min_length=20)([c1, c2])

        assert len(result) == 1
        assert result[0].content == "this is long enough content"


class TestScoreFilter:
    def test_drops_below_threshold(self) -> None:
        from opiko.refine.filters.quality import ScoreFilter

        c1 = make_enriched_result(score=0.3)
        c2 = make_enriched_result(score=0.8)

        result = ScoreFilter(min_score=0.5)([c1, c2])

        assert len(result) == 1
        assert result[0].score == 0.8

    def test_none_threshold_passes_all(self) -> None:
        from opiko.refine.filters.quality import ScoreFilter

        chunks = [make_enriched_result(score=s) for s in [0.1, 0.5, 0.9]]

        result = ScoreFilter(min_score=None)(chunks)

        assert len(result) == 3


class TestFilterChaining:
    def test_chain_two_filters(self) -> None:
        from opiko.refine.filters.dedup import HashDedup
        from opiko.refine.filters.quality import MinLengthFilter

        c1 = make_enriched_result(content_hash="h1", content="short")
        c2 = make_enriched_result(content_hash="h2", content="this is long enough content")
        c3 = make_enriched_result(content_hash="h1", content="short dup")

        filters = [HashDedup(), MinLengthFilter(min_length=20)]
        result = [c1, c2, c3]
        for f in filters:
            result = f(result)

        # HashDedup removes c3 (dup), MinLength removes c1 (too short)
        assert len(result) == 1
        assert result[0].content == "this is long enough content"
