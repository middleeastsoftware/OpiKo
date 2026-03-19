"""Integration tests for PgSearchLogRepo against real PostgreSQL."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from opiko.retrieve.db.pg_models import SearchLogModel
from opiko.retrieve.repository import PgSearchLogRepo


def _make_log(**overrides) -> SearchLogModel:
    defaults = dict(
        query_id=uuid.uuid4(),
        query_text="test query",
        strategy="dense",
        collection="opiko_test",
        top_k=5,
        score_threshold=0.3,
        results_count=3,
        result_chunk_ids=[uuid.uuid4(), uuid.uuid4()],
        result_scores=[0.95, 0.87],
        latency_ms=42.5,
        filters_applied={"source": "test.pdf"},
        created_at=datetime.now(UTC),
    )
    defaults.update(overrides)
    return SearchLogModel(**defaults)


@pytest.fixture
def repo(pg_session_factory) -> PgSearchLogRepo:
    return PgSearchLogRepo(pg_session_factory)


async def test_create_and_get_by_query_id(repo: PgSearchLogRepo) -> None:
    log = _make_log()
    await repo.create(log)

    fetched = await repo.get_by_query_id(log.query_id)
    assert fetched is not None
    assert fetched.query_id == log.query_id
    assert fetched.query_text == "test query"
    assert fetched.strategy == "dense"
    assert fetched.results_count == 3
    assert fetched.latency_ms == pytest.approx(42.5)


async def test_get_by_query_id_not_found(repo: PgSearchLogRepo) -> None:
    result = await repo.get_by_query_id(uuid.uuid4())
    assert result is None


async def test_list_returns_ordered_by_created_at_desc(
    repo: PgSearchLogRepo,
) -> None:
    log1 = _make_log(
        query_text="first",
        created_at=datetime(2025, 1, 1, tzinfo=UTC),
    )
    log2 = _make_log(
        query_text="second",
        created_at=datetime(2025, 6, 1, tzinfo=UTC),
    )
    log3 = _make_log(
        query_text="third",
        created_at=datetime(2025, 12, 1, tzinfo=UTC),
    )
    await repo.create(log1)
    await repo.create(log2)
    await repo.create(log3)

    results = await repo.list(limit=10, offset=0)
    assert len(results) == 3
    assert results[0].query_text == "third"
    assert results[1].query_text == "second"
    assert results[2].query_text == "first"


async def test_list_pagination(repo: PgSearchLogRepo) -> None:
    for i in range(5):
        await repo.create(
            _make_log(
                query_text=f"query {i}",
                created_at=datetime(2025, 1, i + 1, tzinfo=UTC),
            ),
        )

    page1 = await repo.list(limit=2, offset=0)
    page2 = await repo.list(limit=2, offset=2)
    page3 = await repo.list(limit=2, offset=4)

    assert len(page1) == 2
    assert len(page2) == 2
    assert len(page3) == 1


async def test_count(repo: PgSearchLogRepo) -> None:
    assert await repo.count() == 0

    await repo.create(_make_log())
    await repo.create(_make_log())
    assert await repo.count() == 2


async def test_columns_persisted_correctly(repo: PgSearchLogRepo) -> None:
    chunk_ids = [uuid.uuid4(), uuid.uuid4(), uuid.uuid4()]
    scores = [0.95, 0.87, 0.72]
    filters = {"source": "docs/", "file_type": "pdf"}

    log = _make_log(
        collection="opiko_legal",
        top_k=10,
        score_threshold=0.5,
        result_chunk_ids=chunk_ids,
        result_scores=scores,
        filters_applied=filters,
    )
    await repo.create(log)

    fetched = await repo.get_by_query_id(log.query_id)
    assert fetched is not None
    assert fetched.collection == "opiko_legal"
    assert fetched.top_k == 10
    assert fetched.score_threshold == pytest.approx(0.5)
    assert fetched.result_chunk_ids == chunk_ids
    assert fetched.result_scores == [
        pytest.approx(s) for s in scores
    ]
    assert fetched.filters_applied == filters
