"""Integration tests for MongoTraceRepo against real MongoDB."""

from __future__ import annotations

import uuid

import pytest

from opiko.ingest.db.mongo_client import create_mongo_client, get_mongo_database
from opiko.pipeline.models import (
    DroppedChunk,
    PreRetrieveStage,
    RankedChunkTrace,
    RefineStage,
    RetrieveHit,
    RetrieveStage,
    RouteStage,
    Stage,
    StageStatus,
)
from opiko.pipeline.repositories.mongo_trace import MongoTraceRepo
from opiko.shared.config import OpiKoSettings


@pytest.fixture
async def mongo_db():
    settings = OpiKoSettings(mongo_database="opiko_test")
    client = create_mongo_client(settings)
    db = get_mongo_database(client, settings)
    yield db
    await client.drop_database("opiko_test")
    client.close()


@pytest.fixture
def repo(mongo_db) -> MongoTraceRepo:
    return MongoTraceRepo(mongo_db)


def _make_stages() -> tuple[list[Stage], dict[str, uuid.UUID]]:
    """Build one of every stage type; return stages and the ids used in them."""
    hit_chunk_id = uuid.uuid4()
    hit_doc_id = uuid.uuid4()
    ranked_chunk_id = uuid.uuid4()
    dropped_chunk_id = uuid.uuid4()

    stages: list[Stage] = [
        RouteStage(
            status=StageStatus.ok,
            latency_ms=5.0,
            summary="routed to default",
            strategy="dense",
            confidence=0.88,
            collection="opiko_test",
            reasoning="dense beats sparse here",
        ),
        PreRetrieveStage(
            status=StageStatus.ok,
            latency_ms=7.5,
            summary="expanded to 3 queries",
            original_query="what is opiko?",
            transformed_queries=[
                "what is opiko",
                "opiko system overview",
                "opiko architecture",
            ],
            technique="multi_query",
            multi_query_count=3,
            rrf_used=True,
        ),
        RetrieveStage(
            status=StageStatus.ok,
            latency_ms=12.0,
            summary="2 hits",
            top_k=5,
            score_threshold=0.3,
            filters={"collection": "opiko_test"},
            embedding_model="text-embedding-3-small",
            short_circuited=False,
            hits=[
                RetrieveHit(
                    chunk_id=hit_chunk_id,
                    document_id=hit_doc_id,
                    score=0.91,
                    preview="hello world",
                    source="/data/test.pdf",
                    chunk_index=0,
                ),
                RetrieveHit(
                    chunk_id=uuid.uuid4(),
                    document_id=hit_doc_id,
                    score=0.84,
                    preview="another chunk",
                    source="/data/test.pdf",
                    chunk_index=1,
                ),
            ],
        ),
        RefineStage(
            status=StageStatus.ok,
            latency_ms=9.0,
            summary="kept 1, dropped 1",
            steps_applied=["dedup", "rerank", "top_n"],
            rerank_provider="cohere",
            ranked=[
                RankedChunkTrace(
                    chunk_id=ranked_chunk_id,
                    original_score=0.91,
                    rerank_score=0.97,
                    rank=0,
                ),
            ],
            dropped=[
                DroppedChunk(chunk_id=dropped_chunk_id, reason="min_length"),
            ],
        ),
    ]
    ids = {
        "hit_chunk_id": hit_chunk_id,
        "ranked_chunk_id": ranked_chunk_id,
        "dropped_chunk_id": dropped_chunk_id,
    }
    return stages, ids


async def test_upsert_and_get_roundtrips_typed_stages(repo: MongoTraceRepo) -> None:
    run_id = uuid.uuid4()
    stages, ids = _make_stages()

    await repo.upsert(run_id, stages)
    fetched = await repo.get(run_id)

    assert len(fetched) == 4

    # Each stage reconstructs to its exact typed model via the discriminator.
    assert isinstance(fetched[0], RouteStage)
    assert isinstance(fetched[1], PreRetrieveStage)
    assert isinstance(fetched[2], RetrieveStage)
    assert isinstance(fetched[3], RefineStage)

    # Round-tripped models equal the originals (enums, UUIDs, floats preserved).
    assert fetched == stages

    # Spot-check load-bearing nested field values and types.
    route = fetched[0]
    assert isinstance(route, RouteStage)
    assert route.status is StageStatus.ok
    assert route.confidence == pytest.approx(0.88)

    pre = fetched[1]
    assert isinstance(pre, PreRetrieveStage)
    assert pre.transformed_queries == [
        "what is opiko",
        "opiko system overview",
        "opiko architecture",
    ]
    assert pre.rrf_used is True

    retrieve = fetched[2]
    assert isinstance(retrieve, RetrieveStage)
    assert len(retrieve.hits) == 2
    assert retrieve.hits[0].chunk_id == ids["hit_chunk_id"]
    assert isinstance(retrieve.hits[0].chunk_id, uuid.UUID)
    assert retrieve.hits[0].score == pytest.approx(0.91)

    refine = fetched[3]
    assert isinstance(refine, RefineStage)
    assert refine.ranked[0].chunk_id == ids["ranked_chunk_id"]
    assert refine.ranked[0].rerank_score == pytest.approx(0.97)
    assert refine.dropped[0].chunk_id == ids["dropped_chunk_id"]
    assert refine.dropped[0].reason == "min_length"


async def test_get_unknown_run_id_returns_empty(repo: MongoTraceRepo) -> None:
    assert await repo.get(uuid.uuid4()) == []


async def test_upsert_overwrites_not_duplicates(repo: MongoTraceRepo) -> None:
    run_id = uuid.uuid4()
    stages, _ = _make_stages()

    await repo.upsert(run_id, stages)

    # Second upsert for the same run_id replaces the stored stages.
    replacement: list[Stage] = [
        RouteStage(
            status=StageStatus.skipped,
            latency_ms=0.0,
            summary="routing skipped",
        ),
    ]
    await repo.upsert(run_id, replacement)

    fetched = await repo.get(run_id)
    assert len(fetched) == 1
    assert isinstance(fetched[0], RouteStage)
    assert fetched[0].status is StageStatus.skipped

    # No duplicate documents for the same run_id.
    count = await repo._collection.count_documents({"run_id": str(run_id)})
    assert count == 1
