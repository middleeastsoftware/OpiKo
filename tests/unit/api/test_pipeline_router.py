"""Tests for pipeline API endpoints."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from opiko.api.app import create_app
from opiko.api.deps import (
    get_connections,
    get_pipeline_run_repo,
    get_pipeline_runner,
    get_pipeline_trace_repo,
    get_settings,
)
from opiko.pipeline.models import (
    PipelineRun,
    PipelineRunConfig,
    RefineStage,
    RetrieveStage,
    RouteStage,
    RunStatus,
    StageStatus,
)
from opiko.shared.config import OpiKoSettings


def _make_settings() -> OpiKoSettings:
    return OpiKoSettings(pg_password="test")


def _make_run(
    *,
    run_id: uuid.UUID | None = None,
    with_stages: bool = True,
) -> PipelineRun:
    """Build a representative PipelineRun for assertions."""
    stages = []
    if with_stages:
        stages = [
            RouteStage(
                status=StageStatus.skipped,
                latency_ms=0.0,
                summary="routing disabled",
            ),
            RetrieveStage(
                status=StageStatus.ok,
                latency_ms=12.0,
                summary="1 hits",
                top_k=5,
                score_threshold=0.3,
                embedding_model="text-embedding-3-small",
            ),
            RefineStage(
                status=StageStatus.ok,
                latency_ms=8.0,
                summary="1 -> 1 · cohere",
                steps_applied=["dedup", "rerank"],
            ),
        ]
    return PipelineRun(
        id=run_id or uuid.uuid4(),
        query="what is RAG?",
        collection="opiko_test",
        status=RunStatus.completed,
        created_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
        total_latency_ms=42.0,
        config={"top_k": 5, "score_threshold": 0.3, "rerank_enabled": True},
        stages=stages,
    )


@pytest.fixture
def mocks():
    """Shared mocks for runner + repos."""
    mock_conn = MagicMock()
    mock_conn.pg_session_factory = MagicMock()
    mock_conn.mongo_db = MagicMock()

    mock_runner = AsyncMock()
    mock_pg_repo = AsyncMock()
    mock_mongo_repo = AsyncMock()
    return mock_conn, mock_runner, mock_pg_repo, mock_mongo_repo


@pytest.fixture
def app(mocks):
    mock_conn, mock_runner, mock_pg_repo, mock_mongo_repo = mocks
    app = create_app()

    app.dependency_overrides[get_connections] = lambda: mock_conn
    app.dependency_overrides[get_settings] = lambda: _make_settings()
    app.dependency_overrides[get_pipeline_runner] = lambda: mock_runner
    app.dependency_overrides[get_pipeline_run_repo] = lambda: mock_pg_repo
    app.dependency_overrides[get_pipeline_trace_repo] = lambda: mock_mongo_repo
    yield app
    app.dependency_overrides.clear()


class TestRun:
    def test_run_returns_pipeline_run_with_stages(self, app, mocks) -> None:
        _, mock_runner, _, _ = mocks
        run = _make_run()
        mock_runner.run = AsyncMock(return_value=run)

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/pipeline/run",
            json={
                "query": "what is RAG?",
                "collection": "opiko_test",
                "top_k": 7,
                "score_threshold": 0.5,
                "rerank_enabled": False,
            },
        )

        assert resp.status_code == 200
        data = resp.json()
        assert data["query"] == "what is RAG?"
        stage_names = [s["stage"] for s in data["stages"]]
        assert stage_names == ["route", "retrieve", "refine"]

    def test_run_passes_config_from_body(self, app, mocks) -> None:
        _, mock_runner, _, _ = mocks
        mock_runner.run = AsyncMock(return_value=_make_run())

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/pipeline/run",
            json={
                "query": "hello",
                "collection": "mycoll",
                "top_k": 9,
                "score_threshold": 0.42,
                "rerank_enabled": False,
            },
        )

        assert resp.status_code == 200
        mock_runner.run.assert_awaited_once()
        args, kwargs = mock_runner.run.call_args
        # Query passed positionally or by keyword.
        passed_query = kwargs.get("query", args[0] if args else None)
        assert passed_query == "hello"
        config = kwargs.get("config", args[1] if len(args) > 1 else None)
        assert isinstance(config, PipelineRunConfig)
        assert config.collection == "mycoll"
        assert config.top_k == 9
        assert config.score_threshold == 0.42
        assert config.rerank_enabled is False

    def test_run_missing_query_is_422(self, app, mocks) -> None:
        _, mock_runner, _, _ = mocks
        mock_runner.run = AsyncMock(return_value=_make_run())

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post("/pipeline/run", json={"collection": "x"})

        assert resp.status_code == 422
        mock_runner.run.assert_not_awaited()


class TestListRuns:
    def test_list_returns_run_headers(self, app, mocks) -> None:
        _, _, mock_pg_repo, _ = mocks
        runs = [_make_run(with_stages=False), _make_run(with_stages=False)]
        mock_pg_repo.list = AsyncMock(return_value=runs)

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/pipeline/runs?limit=5")

        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 2
        mock_pg_repo.list.assert_awaited_once()
        _, kwargs = mock_pg_repo.list.call_args
        assert kwargs["limit"] == 5

    def test_list_caps_limit_at_100(self, app, mocks) -> None:
        _, _, mock_pg_repo, _ = mocks
        mock_pg_repo.list = AsyncMock(return_value=[])

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/pipeline/runs?limit=100000")

        # Validation should reject anything above the cap rather than silently
        # truncate, OR the router clamps it — accept either but never exceed 100.
        if resp.status_code == 200:
            _, kwargs = mock_pg_repo.list.call_args
            assert kwargs["limit"] <= 100
        else:
            assert resp.status_code == 422

    def test_list_empty(self, app, mocks) -> None:
        _, _, mock_pg_repo, _ = mocks
        mock_pg_repo.list = AsyncMock(return_value=[])

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/pipeline/runs")

        assert resp.status_code == 200
        assert resp.json() == []


class TestGetRun:
    def test_get_run_merges_stages(self, app, mocks) -> None:
        _, _, mock_pg_repo, mock_mongo_repo = mocks
        run_id = uuid.uuid4()
        # PG header carries no stages.
        header = _make_run(run_id=run_id, with_stages=False)
        mock_pg_repo.get = AsyncMock(return_value=header)
        # Mongo supplies the stage traces.
        full = _make_run(run_id=run_id, with_stages=True)
        mock_mongo_repo.get = AsyncMock(return_value=full.stages)

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get(f"/pipeline/runs/{run_id}")

        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == str(run_id)
        stage_names = [s["stage"] for s in data["stages"]]
        assert stage_names == ["route", "retrieve", "refine"]
        mock_pg_repo.get.assert_awaited_once()
        mock_mongo_repo.get.assert_awaited_once()

    def test_get_run_not_found(self, app, mocks) -> None:
        _, _, mock_pg_repo, mock_mongo_repo = mocks
        mock_pg_repo.get = AsyncMock(return_value=None)
        mock_mongo_repo.get = AsyncMock(return_value=[])

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get(f"/pipeline/runs/{uuid.uuid4()}")

        assert resp.status_code == 404
