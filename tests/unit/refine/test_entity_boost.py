"""Tests for entity and keyword score boosting."""

from __future__ import annotations

import pytest

from opiko.refine.filters.entity_boost import EntityBooster
from tests.unit.refine.conftest import make_enriched_result


class TestEntityBooster:
    """Verify entity and keyword boost logic."""

    def test_entity_boost_applied(self) -> None:
        """Chunks with matching entities get boosted scores."""
        c1 = make_enriched_result(
            content="About Python.",
            score=0.5,
            entities=["Python", "Django"],
        )
        c2 = make_enriched_result(
            content="About Java.",
            score=0.6,
            entities=["Java"],
        )

        booster = EntityBooster("Python programming", boost_weight=0.1)
        result = booster([c1, c2])

        # c1 should be boosted (has "Python" entity matching "python" query word)
        boosted_c1 = next(r for r in result if "Python" in r.content)
        assert boosted_c1.score > 0.5

        # c1 should now rank higher than c2 due to boost
        assert result[0].content == "About Python."

    def test_keyword_boost(self) -> None:
        """Keywords get half-weight boost."""
        c = make_enriched_result(
            content="ML text.",
            score=0.5,
            keywords=["machine", "learning"],
        )

        booster = EntityBooster("machine learning", boost_weight=0.2)
        result = booster([c])

        # "machine" matches, "learning" matches -> 2 * 0.2 * 0.5 = 0.2 boost
        assert result[0].score == pytest.approx(0.5 + 0.2, abs=0.01)

    def test_no_entities_passthrough(self) -> None:
        """Chunks without entities/keywords get no boost."""
        c = make_enriched_result(
            content="Plain chunk.",
            score=0.7,
            entities=None,
            keywords=None,
        )

        booster = EntityBooster("some query", boost_weight=0.1)
        result = booster([c])

        assert result[0].score == 0.7

    def test_disabled_via_no_match(self) -> None:
        """When no entities match query words, score stays the same."""
        c = make_enriched_result(
            content="Unrelated.",
            score=0.5,
            entities=["Kubernetes", "Docker"],
        )

        booster = EntityBooster("Python programming", boost_weight=0.1)
        result = booster([c])

        assert result[0].score == 0.5

    def test_partial_entity_match(self) -> None:
        """Partial word match in entity (query word contained in entity)."""
        c = make_enriched_result(
            content="About ML.",
            score=0.5,
            entities=["machine learning"],
        )

        booster = EntityBooster("machine", boost_weight=0.1)
        result = booster([c])

        # "machine" is in "machine learning" -> should match
        assert result[0].score > 0.5

    def test_sort_order(self) -> None:
        """Results are sorted by boosted score descending."""
        c1 = make_enriched_result(content="A.", score=0.3, entities=["Python"])
        c2 = make_enriched_result(content="B.", score=0.8, entities=None)
        c3 = make_enriched_result(
            content="C.", score=0.5, entities=["Python", "FastAPI"]
        )

        booster = EntityBooster("Python FastAPI", boost_weight=0.2)
        result = booster([c1, c2, c3])

        scores = [r.score for r in result]
        assert scores == sorted(scores, reverse=True)

    def test_empty_list(self) -> None:
        """Empty input returns empty output."""
        booster = EntityBooster("query")
        assert booster([]) == []
