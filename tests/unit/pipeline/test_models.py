import uuid
from datetime import UTC, datetime

from opiko.pipeline.models import (
    DroppedChunk,
    PipelineRun,
    RankedChunkTrace,
    RefineStage,
    RouteStage,
    RunStatus,
    StageStatus,
)


def test_route_stage_has_fixed_discriminator():
    s = RouteStage(
        status=StageStatus.ok,
        latency_ms=1.0,
        summary="vector",
        strategy="vector",
        confidence=0.9,
    )
    assert s.stage == "route"
    assert s.strategy == "vector"


def test_refine_stage_records_dropped_with_reasons():
    cid = uuid.uuid4()
    s = RefineStage(
        status=StageStatus.ok,
        latency_ms=2.0,
        summary="5->3",
        steps_applied=["dedup", "rerank"],
        ranked=[
            RankedChunkTrace(chunk_id=cid, original_score=0.5, rerank_score=0.9, rank=1)
        ],
        dropped=[DroppedChunk(chunk_id=uuid.uuid4(), reason="dedup")],
    )
    assert s.dropped[0].reason == "dedup"


def test_pipeline_run_holds_heterogeneous_stages():
    run = PipelineRun(
        query="q",
        status=RunStatus.completed,
        created_at=datetime.now(UTC),
        total_latency_ms=10.0,
        config={"top_k": 5},
        stages=[
            RouteStage(
                status=StageStatus.ok,
                latency_ms=1.0,
                summary="vector",
                strategy="vector",
            )
        ],
    )
    assert run.stages[0].stage == "route"
    assert run.status == "completed"
