"""Tests for retrieve API endpoints."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch

import pytest
from fastapi.testclient import TestClient

from opiko.api.app import create_app
from opiko.api.deps import (
    get_connections,
    get_pre_retrieve_pipeline,
    get_query_router,
    get_refine_pipeline,
    get_search_engine_or_hybrid,
    get_settings,
    get_settings_resolver,
)
from opiko.retrieve.engine import SearchEngine
from opiko.retrieve.models import EnrichedResult, SearchResponse
from opiko.shared.config import OpiKoSettings


def _make_settings() -> OpiKoSettings:
    return OpiKoSettings(pg_password="test")


def _make_search_response() -> SearchResponse:
    result = EnrichedResult(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        score=0.92,
        content="RAG is retrieval augmented generation",
        chunk_index=0,
        source="/docs/rag.pdf",
        file_type="pdf",
        content_hash="a" * 64,
    )
    return SearchResponse(
        query_id=uuid.uuid4(),
        query_text="what is RAG?",
        results=[result],
        total_results=1,
        latency_ms=42.5,
        collection="opiko_test",
        top_k=5,
        score_threshold=0.3,
    )


@pytest.fixture
def app():
    app = create_app()
    mock_conn = MagicMock()
    mock_conn.pg_session_factory = MagicMock()

    mock_refine = AsyncMock()
    # Make refine pipeline raise so the router falls through to raw results
    mock_refine.refine = AsyncMock(side_effect=Exception("no refine in test"))

    app.dependency_overrides[get_connections] = lambda: mock_conn
    app.dependency_overrides[get_settings] = lambda: _make_settings()
    app.dependency_overrides[get_pre_retrieve_pipeline] = lambda: None
    app.dependency_overrides[get_query_router] = lambda: None
    app.dependency_overrides[get_refine_pipeline] = lambda: mock_refine
    app.dependency_overrides[get_settings_resolver] = lambda: _make_settings()
    yield app
    app.dependency_overrides.clear()


class TestSearch:
    def test_search_returns_results(self, app) -> None:
        response_model = _make_search_response()
        mock_engine = AsyncMock()
        mock_engine.search = AsyncMock(return_value=response_model)

        app.dependency_overrides[get_search_engine_or_hybrid] = lambda: mock_engine

        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/retrieve/search",
            json={"query": "what is RAG?"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["total_results"] == 1
        assert data["results"][0]["score"] == 0.92

    def test_search_with_filters(self, app) -> None:
        response_model = _make_search_response()
        mock_engine = AsyncMock()
        mock_engine.search = AsyncMock(return_value=response_model)

        app.dependency_overrides[get_search_engine_or_hybrid] = lambda: mock_engine

        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/retrieve/search",
            json={
                "query": "test",
                "top_k": 10,
                "filters": {"source": "/docs"},
            },
        )

        assert response.status_code == 200


class TestHistory:
    def test_history_returns_list(self, app) -> None:
        mock_log = MagicMock()
        mock_log.query_id = uuid.uuid4()
        mock_log.query_text = "test query"
        mock_log.strategy = "dense"
        mock_log.collection = "opiko_test"
        mock_log.results_count = 3
        mock_log.latency_ms = 42.5
        mock_log.created_at = datetime.now(UTC)

        with patch(
            "opiko.retrieve.repository.PgSearchLogRepo.list",
            new_callable=AsyncMock,
            return_value=[mock_log],
        ):
            client = TestClient(app, raise_server_exceptions=False)
            response = client.get("/retrieve/history?limit=10")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["query_text"] == "test query"

    def test_history_empty(self, app) -> None:
        with patch(
            "opiko.retrieve.repository.PgSearchLogRepo.list",
            new_callable=AsyncMock,
            return_value=[],
        ):
            client = TestClient(app, raise_server_exceptions=False)
            response = client.get("/retrieve/history")

        assert response.status_code == 200
        assert response.json() == []


class TestHistoryDetail:
    def test_get_search_log_found(self, app) -> None:
        query_id = uuid.uuid4()
        mock_log = MagicMock()
        mock_log.query_id = query_id
        mock_log.query_text = "test"
        mock_log.strategy = "dense"
        mock_log.collection = "opiko_test"
        mock_log.top_k = 5
        mock_log.score_threshold = 0.3
        mock_log.results_count = 2
        mock_log.result_chunk_ids = [uuid.uuid4(), uuid.uuid4()]
        mock_log.result_scores = [0.9, 0.8]
        mock_log.latency_ms = 30.0
        mock_log.filters_applied = None
        mock_log.created_at = datetime.now(UTC)

        with patch(
            "opiko.retrieve.repository.PgSearchLogRepo.get_by_query_id",
            new_callable=AsyncMock,
            return_value=mock_log,
        ):
            client = TestClient(app, raise_server_exceptions=False)
            response = client.get(f"/retrieve/history/{query_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["results_count"] == 2

    def test_get_search_log_not_found(self, app) -> None:
        with patch(
            "opiko.retrieve.repository.PgSearchLogRepo.get_by_query_id",
            new_callable=AsyncMock,
            return_value=None,
        ):
            client = TestClient(app, raise_server_exceptions=False)
            response = client.get(
                f"/retrieve/history/{uuid.uuid4()}",
            )

        assert response.status_code == 404


class TestSearchEndToEnd:
    """Wire real SearchEngine through the API to verify full pipeline."""

    def test_search_flows_through_engine(self, app) -> None:
        cid = uuid.uuid4()
        did = uuid.uuid4()

        embedder = MagicMock()
        type(embedder).model_name = PropertyMock(return_value="test-model")
        type(embedder).dimensions = PropertyMock(return_value=3)
        embedder.embed = AsyncMock(return_value=[[0.1, 0.2, 0.3]])

        vector_store = AsyncMock()
        vector_store.search = AsyncMock(
            return_value=[
                {"chunk_id": str(cid), "score": 0.92, "payload": {}},
            ],
        )

        filter_builder = AsyncMock()
        filter_builder.build = AsyncMock(return_value=None)

        hydrator = AsyncMock()
        hydrator.hydrate = AsyncMock(
            return_value=[
                EnrichedResult(
                    chunk_id=cid,
                    document_id=did,
                    score=0.92,
                    content="RAG is retrieval augmented generation",
                    chunk_index=0,
                    source="/docs/rag.pdf",
                    file_type="pdf",
                    content_hash="a" * 64,
                    summary="Explains RAG",
                ),
            ],
        )

        search_logger = AsyncMock()
        search_logger.log = AsyncMock()

        settings = OpiKoSettings(
            pg_password="test",
            retrieve_top_k=5,
            retrieve_score_threshold=0.3,
        )
        engine = SearchEngine(
            embedder=embedder,
            vector_store=vector_store,
            filter_builder=filter_builder,
            hydrator=hydrator,
            search_logger=search_logger,
            settings=settings,
        )
        app.dependency_overrides[get_search_engine_or_hybrid] = lambda: engine

        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/retrieve/search",
            json={"query": "what is RAG?"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["total_results"] == 1
        assert data["results"][0]["content"] == "RAG is retrieval augmented generation"
        assert data["results"][0]["score"] == 0.92
        assert data["results"][0]["summary"] == "Explains RAG"
        assert data["collection"] == "all"

        # Verify all pipeline stages were called
        embedder.embed.assert_awaited_once()
        vector_store.search.assert_awaited_once()
        hydrator.hydrate.assert_awaited_once()
        search_logger.log.assert_awaited_once()


class TestSearchCreatesHistory:
    """Verify that a search creates a log entry retrievable via history."""

    def test_search_log_appears_in_history(self, app) -> None:
        captured_logs: list[MagicMock] = []

        async def capture_log(query, response):
            captured_logs.append(
                MagicMock(
                    query_id=query.id,
                    query_text=query.text,
                    strategy="dense",
                    collection=response.collection,
                    results_count=response.total_results,
                    latency_ms=response.latency_ms,
                    created_at=datetime.now(UTC),
                )
            )

        embedder = MagicMock()
        type(embedder).model_name = PropertyMock(return_value="test")
        type(embedder).dimensions = PropertyMock(return_value=3)
        embedder.embed = AsyncMock(return_value=[[0.1, 0.2, 0.3]])

        vector_store = AsyncMock()
        vector_store.search = AsyncMock(return_value=[])

        search_logger = AsyncMock()
        search_logger.log = AsyncMock(side_effect=capture_log)

        settings = OpiKoSettings(pg_password="test")
        engine = SearchEngine(
            embedder=embedder,
            vector_store=vector_store,
            filter_builder=AsyncMock(build=AsyncMock(return_value=None)),
            hydrator=AsyncMock(hydrate=AsyncMock(return_value=[])),
            search_logger=search_logger,
            settings=settings,
        )
        app.dependency_overrides[get_search_engine_or_hybrid] = lambda: engine

        client = TestClient(app, raise_server_exceptions=False)

        # Execute search
        search_resp = client.post(
            "/retrieve/search",
            json={"query": "test history query"},
        )
        assert search_resp.status_code == 200

        # Verify logger was called
        assert len(captured_logs) == 1
        assert captured_logs[0].query_text == "test history query"

        # Verify history returns the captured entry
        with patch(
            "opiko.retrieve.repository.PgSearchLogRepo.list",
            new_callable=AsyncMock,
            return_value=captured_logs,
        ):
            history_resp = client.get("/retrieve/history")

        assert history_resp.status_code == 200
        history_data = history_resp.json()
        assert len(history_data) == 1
        assert history_data[0]["query_text"] == "test history query"
