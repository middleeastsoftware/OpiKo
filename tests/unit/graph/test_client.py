"""Tests for opiko.graph.client."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from opiko.graph.client import GraphClient
from opiko.graph.models import GraphRelation


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_driver() -> MagicMock:
    """Create a mock Neo4j AsyncDriver."""
    driver = MagicMock()
    session = AsyncMock()
    result = AsyncMock()
    result.__aiter__ = MagicMock(return_value=iter([]))
    session.run = AsyncMock(return_value=result)
    session_cm = AsyncMock()
    session_cm.__aenter__ = AsyncMock(return_value=session)
    session_cm.__aexit__ = AsyncMock(return_value=False)
    driver.session.return_value = session_cm
    return driver


def _make_record(**kwargs) -> MagicMock:
    """Create a mock Neo4j Record that supports dict() and .get()."""
    record = MagicMock()
    record.__iter__ = MagicMock(return_value=iter(kwargs.items()))
    record.keys = MagicMock(return_value=list(kwargs.keys()))
    record.get = lambda k, default=None: kwargs.get(k, default)
    record.__getitem__ = lambda self, k: kwargs[k]
    # Support dict(record) via items
    record.items = MagicMock(return_value=list(kwargs.items()))
    return record


def _setup_session_results(driver: MagicMock, records: list) -> None:
    """Configure the mock driver to return specific records."""
    session = AsyncMock()
    result = AsyncMock()
    result.__aiter__ = MagicMock(return_value=iter(records))
    # Support [dict(record) async for record in result]
    result.__aiter__ = lambda self: _async_iter(records)
    session.run = AsyncMock(return_value=result)
    session_cm = AsyncMock()
    session_cm.__aenter__ = AsyncMock(return_value=session)
    session_cm.__aexit__ = AsyncMock(return_value=False)
    driver.session.return_value = session_cm


class _async_iter:
    """Helper to create an async iterator from a list."""

    def __init__(self, items):
        self._items = iter(items)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self._items)
        except StopIteration:
            raise StopAsyncIteration


# ---------------------------------------------------------------------------
# Tests: search_entities
# ---------------------------------------------------------------------------


class TestSearchEntities:
    async def test_fulltext_returns_results(self) -> None:
        driver = _make_driver()
        record = _make_record(
            id="uuid-1",
            label="Person",
            name="Alice",
            description="A researcher",
            trust_score=0.9,
            source_doc="doc.pdf",
        )
        _setup_session_results(driver, [record])

        client = GraphClient(driver)
        results = await client.search_entities("Alice")

        assert len(results) == 1
        assert results[0]["name"] == "Alice"

    async def test_fallback_on_exception(self) -> None:
        """When fulltext index fails, falls back to CONTAINS scan."""
        driver = MagicMock()

        # First call (fulltext) raises, second call (fallback) succeeds
        call_count = 0

        async def _session_factory(_self=None):
            nonlocal call_count
            session = AsyncMock()
            if call_count == 0:
                call_count += 1
                session.run = AsyncMock(side_effect=Exception("index not found"))
            else:
                record = _make_record(
                    id="uuid-2", label="Person", name="Bob",
                    description="", trust_score=0.8, source_doc="doc.pdf",
                )
                result = AsyncMock()
                result.__aiter__ = lambda self: _async_iter([record])
                session.run = AsyncMock(return_value=result)
            return session

        session_cm = AsyncMock()
        session_cm.__aenter__ = _session_factory
        session_cm.__aexit__ = AsyncMock(return_value=False)
        driver.session.return_value = session_cm

        client = GraphClient(driver)
        results = await client.search_entities("Bob")
        assert len(results) == 1

    async def test_empty_results_triggers_fallback(self) -> None:
        """Empty fulltext result triggers fallback to CONTAINS."""
        driver = MagicMock()
        call_count = 0

        async def _session_factory(_self=None):
            nonlocal call_count
            session = AsyncMock()
            if call_count == 0:
                call_count += 1
                result = AsyncMock()
                result.__aiter__ = lambda self: _async_iter([])
                session.run = AsyncMock(return_value=result)
            else:
                record = _make_record(
                    id="uuid-3", label="Location", name="Berlin",
                    description="", trust_score=0.7, source_doc="geo.pdf",
                )
                result = AsyncMock()
                result.__aiter__ = lambda self: _async_iter([record])
                session.run = AsyncMock(return_value=result)
            return session

        session_cm = AsyncMock()
        session_cm.__aenter__ = _session_factory
        session_cm.__aexit__ = AsyncMock(return_value=False)
        driver.session.return_value = session_cm

        client = GraphClient(driver)
        results = await client.search_entities("Berlin")
        assert len(results) == 1


# ---------------------------------------------------------------------------
# Tests: get_entity_relations
# ---------------------------------------------------------------------------


class TestGetEntityRelations:
    async def test_returns_graph_relations(self) -> None:
        driver = _make_driver()
        record = _make_record(
            from_name="Alice",
            relation_type="WORKS_AT",
            to_name="Acme",
            trust_score=0.9,
            evidence_text="Alice works at Acme.",
            description="Employment",
        )
        _setup_session_results(driver, [record])

        client = GraphClient(driver)
        relations = await client.get_entity_relations("uuid-1", hops=2)

        assert len(relations) == 1
        assert isinstance(relations[0], GraphRelation)
        assert relations[0].from_entity == "Alice"
        assert relations[0].relation_type == "WORKS_AT"
        assert relations[0].to_entity == "Acme"

    async def test_skips_null_names(self) -> None:
        driver = _make_driver()
        record = _make_record(
            from_name="Alice",
            relation_type="WORKS_AT",
            to_name=None,
            trust_score=0.9,
            evidence_text="",
            description="",
        )
        _setup_session_results(driver, [record])

        client = GraphClient(driver)
        relations = await client.get_entity_relations("uuid-1")
        assert len(relations) == 0

    async def test_skips_empty_names(self) -> None:
        driver = _make_driver()
        record = _make_record(
            from_name="",
            relation_type="WORKS_AT",
            to_name="Acme",
            trust_score=0.9,
            evidence_text="",
            description="",
        )
        _setup_session_results(driver, [record])

        client = GraphClient(driver)
        relations = await client.get_entity_relations("uuid-1")
        assert len(relations) == 0

    async def test_hops_capped_at_3(self) -> None:
        driver = _make_driver()
        _setup_session_results(driver, [])

        client = GraphClient(driver)
        await client.get_entity_relations("uuid-1", hops=10)

        # Check the limit param was 20 * min(10, 3) = 60
        session_cm = driver.session.return_value
        session = await session_cm.__aenter__()
        call_args = session.run.call_args
        assert call_args[0][1]["limit"] == 60


# ---------------------------------------------------------------------------
# Tests: get_context_for_entities
# ---------------------------------------------------------------------------


class TestGetContextForEntities:
    async def test_deduplicates_by_entity_id(self) -> None:
        driver = _make_driver()
        record = _make_record(
            id="uuid-1", label="Person", name="Alice",
            description="", trust_score=0.9, source_doc="doc.pdf",
        )
        _setup_session_results(driver, [record])

        client = GraphClient(driver)
        # Pass the same entity twice
        entities, relations = await client.get_context_for_entities(
            [("Alice", "Person"), ("Alice", "Person")]
        )
        # Entity should only appear once
        assert len(entities) == 1

    async def test_empty_entities_returns_empty(self) -> None:
        driver = _make_driver()
        client = GraphClient(driver)
        entities, relations = await client.get_context_for_entities([])
        assert entities == []
        assert relations == []


# ---------------------------------------------------------------------------
# Tests: health_check
# ---------------------------------------------------------------------------


class TestHealthCheck:
    async def test_healthy(self) -> None:
        driver = _make_driver()
        client = GraphClient(driver)
        assert await client.health_check() is True

    async def test_unhealthy(self) -> None:
        driver = MagicMock()
        session = AsyncMock()
        session.run = AsyncMock(side_effect=Exception("connection refused"))
        session_cm = AsyncMock()
        session_cm.__aenter__ = AsyncMock(return_value=session)
        session_cm.__aexit__ = AsyncMock(return_value=False)
        driver.session.return_value = session_cm

        client = GraphClient(driver)
        assert await client.health_check() is False

    async def test_never_raises(self) -> None:
        """health_check must return bool, never raise."""
        driver = MagicMock()
        driver.session.side_effect = RuntimeError("driver dead")
        client = GraphClient(driver)
        result = await client.health_check()
        assert result is False
