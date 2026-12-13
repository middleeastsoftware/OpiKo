"""Unit tests for the pipeline repositories (mocked DB clients).

The repos are also covered end-to-end by tests/integration/pipeline, but CI
runs only tests/unit (no DB services), so these mock the Motor collection /
SQLAlchemy session to exercise the mapping logic here too.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from opiko.pipeline.db.pg_models import PipelineRunModel
from opiko.pipeline.models import (
    PipelineRun,
    RetrieveHit,
    RetrieveStage,
    RouteStage,
    RunStatus,
    StageStatus,
)
from opiko.pipeline.repositories.mongo_trace import MongoTraceRepo
from opiko.pipeline.repositories.pg_run import PgPipelineRunRepo


def _run(**overrides) -> PipelineRun:
    defaults = dict(
        query="q",
        collection="verify",
        status=RunStatus.completed,
        created_at=datetime.now(UTC),
        total_latency_ms=12.3,
        config={"top_k": 5},
        stages=[RouteStage(status=StageStatus.ok, latency_ms=1.0, summary="r")],
    )
    defaults.update(overrides)
    return PipelineRun(**defaults)


def _model(run: PipelineRun) -> PipelineRunModel:
    return PipelineRunModel(
        id=run.id,
        query=run.query,
        collection=run.collection,
        status=run.status.value,
        created_at=run.created_at,
        completed_at=None,
        total_latency_ms=run.total_latency_ms,
        config=run.config,
        search_log_id=None,
        refine_log_id=None,
    )


# --------------------------- MongoTraceRepo ---------------------------


@pytest.fixture
def mongo_collection():
    coll = MagicMock()
    coll.create_index = AsyncMock()
    coll.update_one = AsyncMock()
    coll.find_one = AsyncMock()
    return coll


@pytest.fixture
def mongo_repo(mongo_collection):
    db = MagicMock()
    db.__getitem__.return_value = mongo_collection
    return MongoTraceRepo(db)


@pytest.mark.asyncio
async def test_mongo_ensure_indexes(mongo_repo, mongo_collection):
    await mongo_repo.ensure_indexes()
    mongo_collection.create_index.assert_awaited_once_with("run_id", unique=True)


@pytest.mark.asyncio
async def test_mongo_upsert_serializes_stages(mongo_repo, mongo_collection):
    rid = uuid.uuid4()
    stages = [
        RouteStage(
            status=StageStatus.ok, latency_ms=1.0, summary="r", strategy="vector"
        )
    ]
    await mongo_repo.upsert(rid, stages)
    args, kwargs = mongo_collection.update_one.call_args
    assert args[0] == {"run_id": str(rid)}
    assert kwargs.get("upsert") is True
    doc = args[1]["$set"]
    assert doc["run_id"] == str(rid)
    assert doc["stages"][0]["stage"] == "route"


@pytest.mark.asyncio
async def test_mongo_get_reconstructs_typed_stages(mongo_repo, mongo_collection):
    rid, cid, did = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    mongo_collection.find_one.return_value = {
        "run_id": str(rid),
        "stages": [
            {
                "stage": "route",
                "status": "ok",
                "latency_ms": 1.0,
                "summary": "r",
                "strategy": "vector",
            },
            {
                "stage": "retrieve",
                "status": "ok",
                "latency_ms": 2.0,
                "summary": "h",
                "top_k": 5,
                "score_threshold": 0.3,
                "hits": [
                    {
                        "chunk_id": str(cid),
                        "document_id": str(did),
                        "score": 0.9,
                        "preview": "p",
                        "source": "s.md",
                        "chunk_index": 0,
                    }
                ],
                "embedding_model": "m",
                "short_circuited": False,
            },
        ],
    }
    stages = await mongo_repo.get(rid)
    assert isinstance(stages[0], RouteStage)
    assert isinstance(stages[1], RetrieveStage)
    assert isinstance(stages[1].hits[0], RetrieveHit)
    assert stages[1].hits[0].chunk_id == cid


@pytest.mark.asyncio
async def test_mongo_get_absent_returns_empty(mongo_repo, mongo_collection):
    mongo_collection.find_one.return_value = None
    assert await mongo_repo.get(uuid.uuid4()) == []


# --------------------------- PgPipelineRunRepo ---------------------------


@pytest.fixture
def pg_session():
    s = MagicMock()
    s.add = MagicMock()
    s.flush = AsyncMock()
    s.scalar = AsyncMock()
    s.scalars = AsyncMock()
    return s


@pytest.fixture
def pg_repo():
    return PgPipelineRunRepo(MagicMock())


@pytest.mark.asyncio
async def test_pg_insert_adds_header(pg_repo, pg_session):
    run = _run()
    await pg_repo.insert(run, session=pg_session)
    pg_session.add.assert_called_once()
    model = pg_session.add.call_args[0][0]
    assert isinstance(model, PipelineRunModel)
    assert model.id == run.id
    assert model.status == "completed"
    pg_session.flush.assert_awaited_once()


@pytest.mark.asyncio
async def test_pg_get_reconstructs_header(pg_repo, pg_session):
    run = _run()
    pg_session.scalar.return_value = _model(run)
    got = await pg_repo.get(run.id, session=pg_session)
    assert got is not None
    assert got.id == run.id
    assert got.status == RunStatus.completed
    assert got.stages == []  # header-only; stages live in Mongo


@pytest.mark.asyncio
async def test_pg_get_missing_returns_none(pg_repo, pg_session):
    pg_session.scalar.return_value = None
    assert await pg_repo.get(uuid.uuid4(), session=pg_session) is None


@pytest.mark.asyncio
async def test_pg_list_orders_results(pg_repo, pg_session):
    run = _run()
    pg_session.scalars.return_value = [_model(run)]
    runs = await pg_repo.list(limit=10, offset=0, session=pg_session)
    assert len(runs) == 1
    assert runs[0].id == run.id
