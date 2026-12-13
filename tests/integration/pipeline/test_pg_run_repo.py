"""Integration tests for PgPipelineRunRepo against real PostgreSQL."""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

import opiko.pipeline.db.pg_models  # noqa: F401  # register PipelineRunModel
from opiko.ingest.db.pg_models import Base
from opiko.pipeline.models import (
    PipelineRun,
    RetrieveHit,
    RetrieveStage,
    RouteStage,
    RunStatus,
    StageStatus,
)
from opiko.pipeline.repositories.pg_run import PgPipelineRunRepo
from opiko.shared.config import OpiKoSettings


@pytest.fixture
def settings() -> OpiKoSettings:
    return OpiKoSettings()


@pytest.fixture
async def pg_engine(settings: OpiKoSettings) -> AsyncGenerator:
    engine = create_async_engine(settings.pg_dsn, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture
async def pg_session_factory(pg_engine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(pg_engine, expire_on_commit=False)


@pytest.fixture
def repo(pg_session_factory) -> PgPipelineRunRepo:
    return PgPipelineRunRepo(pg_session_factory)


def _make_run(**overrides) -> PipelineRun:
    # Build with a couple of stages to prove they are ignored, not errored.
    stages = [
        RouteStage(
            status=StageStatus.ok,
            latency_ms=5.0,
            summary="routed to default",
            strategy="dense",
            collection="opiko_test",
        ),
        RetrieveStage(
            status=StageStatus.ok,
            latency_ms=12.0,
            summary="3 hits",
            top_k=5,
            score_threshold=0.3,
            embedding_model="text-embedding-3-small",
            hits=[
                RetrieveHit(
                    chunk_id=uuid.uuid4(),
                    document_id=uuid.uuid4(),
                    score=0.91,
                    preview="hello world",
                    source="/data/test.pdf",
                    chunk_index=0,
                )
            ],
        ),
    ]
    defaults = dict(
        id=uuid.uuid4(),
        query="what is opiko?",
        collection="opiko_test",
        status=RunStatus.completed,
        created_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
        total_latency_ms=42.5,
        config={"top_k": 5, "rerank": True},
        stages=stages,
        search_log_id=uuid.uuid4(),
        refine_log_id=uuid.uuid4(),
    )
    defaults.update(overrides)
    return PipelineRun(**defaults)


async def test_insert_and_get_roundtrips_header(repo: PgPipelineRunRepo) -> None:
    run = _make_run()
    await repo.insert(run)

    fetched = await repo.get(run.id)
    assert fetched is not None
    assert fetched.id == run.id
    assert fetched.query == "what is opiko?"
    assert fetched.collection == "opiko_test"
    assert fetched.status is RunStatus.completed
    assert fetched.total_latency_ms == pytest.approx(42.5)
    assert fetched.config == {"top_k": 5, "rerank": True}
    assert fetched.search_log_id == run.search_log_id
    assert fetched.refine_log_id == run.refine_log_id
    assert fetched.completed_at is not None


async def test_stages_are_ignored_not_errored(repo: PgPipelineRunRepo) -> None:
    run = _make_run()
    assert len(run.stages) == 2  # built with stages
    await repo.insert(run)

    fetched = await repo.get(run.id)
    assert fetched is not None
    # Stages live in Mongo; the PG header store reconstructs an empty list.
    assert fetched.stages == []


async def test_get_not_found_returns_none(repo: PgPipelineRunRepo) -> None:
    assert await repo.get(uuid.uuid4()) is None


async def test_insert_with_nullable_fields(repo: PgPipelineRunRepo) -> None:
    run = _make_run(
        collection=None,
        completed_at=None,
        config={},
        search_log_id=None,
        refine_log_id=None,
        status=RunStatus.running,
    )
    await repo.insert(run)

    fetched = await repo.get(run.id)
    assert fetched is not None
    assert fetched.collection is None
    assert fetched.completed_at is None
    assert fetched.config == {}
    assert fetched.search_log_id is None
    assert fetched.refine_log_id is None
    assert fetched.status is RunStatus.running


async def test_list_returns_newest_first(repo: PgPipelineRunRepo) -> None:
    older = _make_run(query="older", created_at=datetime(2025, 1, 1, tzinfo=UTC))
    middle = _make_run(query="middle", created_at=datetime(2025, 6, 1, tzinfo=UTC))
    newer = _make_run(query="newer", created_at=datetime(2025, 12, 1, tzinfo=UTC))
    await repo.insert(older)
    await repo.insert(middle)
    await repo.insert(newer)

    results = await repo.list(limit=10, offset=0)
    assert [r.query for r in results] == ["newer", "middle", "older"]
    assert all(r.stages == [] for r in results)


async def test_list_pagination(repo: PgPipelineRunRepo) -> None:
    for i in range(5):
        await repo.insert(
            _make_run(query=f"q{i}", created_at=datetime(2025, 1, i + 1, tzinfo=UTC))
        )

    page1 = await repo.list(limit=2, offset=0)
    page2 = await repo.list(limit=2, offset=2)
    page3 = await repo.list(limit=2, offset=4)

    assert len(page1) == 2
    assert len(page2) == 2
    assert len(page3) == 1
