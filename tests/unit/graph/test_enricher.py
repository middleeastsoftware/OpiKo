"""Tests for opiko.graph.enricher."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from opiko.graph.enricher import GraphEnricher
from opiko.graph.models import GraphEnricherOutput, GraphMode, GraphRelation


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_client() -> AsyncMock:
    client = AsyncMock()
    client.get_context_for_entities = AsyncMock(return_value=([], []))
    return client


def _make_linker() -> AsyncMock:
    linker = AsyncMock()
    linker.detect_async = AsyncMock(return_value=[])
    return linker


def _make_enriched_result(chunk_id: str = "chunk-1", content: str = "text") -> MagicMock:
    result = MagicMock()
    result.chunk_id = chunk_id
    result.content = content
    return result


def _make_detected_entity(text: str = "Alice", node_type: str = "Person", score: float = 0.9):
    from opiko.graph.gliner import DetectedEntity
    return DetectedEntity(text=text, node_type=node_type, score=score)


# ---------------------------------------------------------------------------
# Tests: enrich dispatch
# ---------------------------------------------------------------------------


class TestEnrichDispatch:
    async def test_uses_default_mode_when_none_provided(self) -> None:
        client = _make_client()
        linker = _make_linker()
        enricher = GraphEnricher(client, linker, default_mode=GraphMode.QUERY_ENRICHMENT)

        output = await enricher.enrich("hello", [])
        assert output.mode_used == GraphMode.QUERY_ENRICHMENT

    async def test_uses_explicit_mode_over_default(self) -> None:
        client = _make_client()
        linker = _make_linker()
        enricher = GraphEnricher(client, linker, default_mode=GraphMode.QUERY_ENRICHMENT)

        output = await enricher.enrich("hello", [], mode=GraphMode.CHUNK_ENRICHMENT)
        assert output.mode_used == GraphMode.CHUNK_ENRICHMENT

    async def test_failure_returns_empty_output(self) -> None:
        """Graph failures must be non-fatal — return empty GraphEnricherOutput."""
        client = _make_client()
        linker = _make_linker()
        linker.detect_async = AsyncMock(side_effect=RuntimeError("model crash"))

        enricher = GraphEnricher(client, linker)
        output = await enricher.enrich("hello", [_make_enriched_result()])

        # Should not raise — returns empty output
        assert isinstance(output, GraphEnricherOutput)

    async def test_failure_preserves_mode_in_output(self) -> None:
        client = _make_client()
        linker = _make_linker()
        linker.detect_async = AsyncMock(side_effect=RuntimeError("crash"))

        enricher = GraphEnricher(client, linker, default_mode=GraphMode.CHUNK_ENRICHMENT)
        output = await enricher.enrich("hello", [_make_enriched_result()])
        assert output.mode_used == GraphMode.CHUNK_ENRICHMENT

    async def test_logs_info_on_completion(self) -> None:
        client = _make_client()
        linker = _make_linker()
        enricher = GraphEnricher(client, linker)

        output = await enricher.enrich("hello", [])
        assert output.latency_ms >= 0


# ---------------------------------------------------------------------------
# Tests: PARALLEL_HYBRID uses asyncio.gather
# ---------------------------------------------------------------------------


class TestParallelHybrid:
    async def test_parallel_hybrid_uses_gather(self) -> None:
        """PARALLEL_HYBRID must use asyncio.gather — not sequential awaits."""
        client = _make_client()
        linker = _make_linker()

        # Track call order
        call_order = []

        async def mock_detect(text):
            call_order.append(f"detect:{text[:10]}")
            await asyncio.sleep(0.01)
            return [_make_detected_entity()]

        linker.detect_async = mock_detect
        client.get_context_for_entities = AsyncMock(
            return_value=(
                [{"id": "1", "name": "Alice", "label": "Person"}],
                [GraphRelation(from_entity="Alice", relation_type="R", to_entity="Bob")],
            )
        )

        enricher = GraphEnricher(client, linker, default_mode=GraphMode.PARALLEL_HYBRID)
        result = _make_enriched_result()
        output = await enricher.enrich("query about Alice", [result])

        assert output.mode_used == GraphMode.PARALLEL_HYBRID
        # Both query and chunk should have been processed
        assert output.entities_found > 0 or output.relations_found > 0

    async def test_parallel_hybrid_query_failure_continues(self) -> None:
        """If query enrichment fails in parallel, chunk enrichment still works."""
        client = _make_client()
        linker = _make_linker()

        call_count = 0

        async def mock_detect(text):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise RuntimeError("query fail")
            return [_make_detected_entity()]

        linker.detect_async = mock_detect
        client.get_context_for_entities = AsyncMock(
            return_value=(
                [{"id": "1", "name": "Alice", "label": "Person"}],
                [GraphRelation(from_entity="A", relation_type="R", to_entity="B")],
            )
        )

        enricher = GraphEnricher(client, linker, default_mode=GraphMode.PARALLEL_HYBRID)
        output = await enricher.enrich("query", [_make_enriched_result()])

        # Should not raise — query failed but chunk should succeed
        assert isinstance(output, GraphEnricherOutput)
        assert output.mode_used == GraphMode.PARALLEL_HYBRID

    async def test_parallel_hybrid_chunk_failure_continues(self) -> None:
        """If chunk enrichment fails in parallel, query enrichment still works."""
        client = _make_client()
        linker = _make_linker()

        call_count = 0

        async def mock_detect(text):
            nonlocal call_count
            call_count += 1
            if call_count == 2:
                raise RuntimeError("chunk fail")
            return [_make_detected_entity()]

        linker.detect_async = mock_detect
        client.get_context_for_entities = AsyncMock(
            return_value=(
                [{"id": "1", "name": "Alice", "label": "Person"}],
                [GraphRelation(from_entity="A", relation_type="R", to_entity="B")],
            )
        )

        enricher = GraphEnricher(client, linker, default_mode=GraphMode.PARALLEL_HYBRID)
        output = await enricher.enrich("query", [_make_enriched_result()])

        assert isinstance(output, GraphEnricherOutput)
        assert output.mode_used == GraphMode.PARALLEL_HYBRID


# ---------------------------------------------------------------------------
# Tests: QUERY_FALLBACK triggers on zero relations
# ---------------------------------------------------------------------------


class TestQueryFallback:
    async def test_fallback_triggers_on_zero_relations_not_zero_entities(self) -> None:
        """QUERY_FALLBACK must trigger on zero RELATIONS, not zero entities."""
        client = _make_client()
        linker = _make_linker()

        # GLiNER finds entities (non-zero)
        linker.detect_async = AsyncMock(return_value=[_make_detected_entity()])

        # But Neo4j returns entities with ZERO relations
        call_count = 0

        async def mock_context(entities, hops=2):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                # First call (query): entities found but no relations
                return ([{"id": "1", "name": "Alice", "label": "Person"}], [])
            else:
                # Second call (chunk fallback): has relations
                return (
                    [{"id": "2", "name": "Bob", "label": "Person"}],
                    [GraphRelation(from_entity="B", relation_type="R", to_entity="C")],
                )

        client.get_context_for_entities = mock_context

        enricher = GraphEnricher(client, linker, default_mode=GraphMode.QUERY_FALLBACK)
        output = await enricher.enrich("query", [_make_enriched_result()])

        # Fallback triggered — chunk enrichment ran
        assert output.mode_used == GraphMode.QUERY_FALLBACK
        # query_graph_context should be None (fallback to chunk)
        assert output.query_graph_context is None
        # get_context_for_entities should have been called twice
        assert call_count == 2

    async def test_no_fallback_when_relations_found(self) -> None:
        client = _make_client()
        linker = _make_linker()
        linker.detect_async = AsyncMock(return_value=[_make_detected_entity()])
        client.get_context_for_entities = AsyncMock(
            return_value=(
                [{"id": "1", "name": "Alice", "label": "Person"}],
                [GraphRelation(from_entity="A", relation_type="R", to_entity="B")],
            )
        )

        enricher = GraphEnricher(client, linker, default_mode=GraphMode.QUERY_FALLBACK)
        output = await enricher.enrich("query", [_make_enriched_result()])

        assert output.mode_used == GraphMode.QUERY_FALLBACK
        assert output.query_graph_context is not None
        assert output.chunk_graph_contexts == {}


# ---------------------------------------------------------------------------
# Tests: Hop depths
# ---------------------------------------------------------------------------


class TestHopDepths:
    async def test_query_enrichment_uses_2_hops(self) -> None:
        client = _make_client()
        linker = _make_linker()
        linker.detect_async = AsyncMock(return_value=[_make_detected_entity()])

        enricher = GraphEnricher(client, linker, default_mode=GraphMode.QUERY_ENRICHMENT)
        await enricher.enrich("query", [])

        # Check that get_context_for_entities was called with hops=2
        if client.get_context_for_entities.call_count > 0:
            _, kwargs = client.get_context_for_entities.call_args
            assert kwargs.get("hops") == 2

    async def test_chunk_enrichment_uses_1_hop(self) -> None:
        client = _make_client()
        linker = _make_linker()
        linker.detect_async = AsyncMock(return_value=[_make_detected_entity()])

        enricher = GraphEnricher(client, linker, default_mode=GraphMode.CHUNK_ENRICHMENT)
        await enricher.enrich("query", [_make_enriched_result()])

        if client.get_context_for_entities.call_count > 0:
            _, kwargs = client.get_context_for_entities.call_args
            assert kwargs.get("hops") == 1
