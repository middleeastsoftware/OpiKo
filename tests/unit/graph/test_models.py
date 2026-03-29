"""Tests for opiko.graph.models."""

from __future__ import annotations

from opiko.graph.models import GraphEnricherOutput, GraphMode, GraphRelation


class TestGraphMode:
    def test_members(self) -> None:
        assert GraphMode.PARALLEL_HYBRID == "PARALLEL_HYBRID"
        assert GraphMode.CHUNK_ENRICHMENT == "CHUNK_ENRICHMENT"
        assert GraphMode.QUERY_FALLBACK == "QUERY_FALLBACK"
        assert GraphMode.QUERY_ENRICHMENT == "QUERY_ENRICHMENT"

    def test_is_str_enum(self) -> None:
        assert isinstance(GraphMode.PARALLEL_HYBRID, str)

    def test_all_members_count(self) -> None:
        assert len(GraphMode) == 4


class TestGraphRelation:
    def test_required_fields(self) -> None:
        rel = GraphRelation(
            from_entity="Alice",
            relation_type="WORKS_AT",
            to_entity="Acme",
        )
        assert rel.from_entity == "Alice"
        assert rel.relation_type == "WORKS_AT"
        assert rel.to_entity == "Acme"
        assert rel.trust_score is None
        assert rel.evidence_text is None
        assert rel.description is None

    def test_all_fields(self) -> None:
        rel = GraphRelation(
            from_entity="Alice",
            relation_type="WORKS_AT",
            to_entity="Acme",
            trust_score=0.95,
            evidence_text="Alice joined Acme in 2020.",
            description="Employment relationship",
        )
        assert rel.trust_score == 0.95
        assert rel.evidence_text == "Alice joined Acme in 2020."

    def test_frozen(self) -> None:
        rel = GraphRelation(
            from_entity="A", relation_type="R", to_entity="B"
        )
        import pytest

        with pytest.raises(Exception):
            rel.from_entity = "C"  # type: ignore[misc]


class TestGraphEnricherOutput:
    def test_defaults(self) -> None:
        output = GraphEnricherOutput()
        assert output.query_graph_context is None
        assert output.chunk_graph_contexts == {}
        assert output.mode_used == GraphMode.QUERY_ENRICHMENT
        assert output.entities_found == 0
        assert output.relations_found == 0
        assert output.latency_ms == 0.0

    def test_custom_values(self) -> None:
        output = GraphEnricherOutput(
            query_graph_context="ctx",
            chunk_graph_contexts={"a": "b"},
            mode_used=GraphMode.PARALLEL_HYBRID,
            entities_found=5,
            relations_found=10,
            latency_ms=42.5,
        )
        assert output.query_graph_context == "ctx"
        assert output.chunk_graph_contexts == {"a": "b"}
        assert output.mode_used == GraphMode.PARALLEL_HYBRID
        assert output.entities_found == 5

    def test_frozen(self) -> None:
        output = GraphEnricherOutput()
        import pytest

        with pytest.raises(Exception):
            output.entities_found = 99  # type: ignore[misc]
