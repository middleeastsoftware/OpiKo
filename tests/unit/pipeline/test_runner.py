"""Unit tests for PipelineRunner with mocked collaborators."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock

import pytest

from opiko.pipeline.models import (
    PipelineRunConfig,
    RefineStage,
    RetrieveStage,
    RunStatus,
)
from opiko.pipeline.runner import PipelineRunner
from opiko.pre_retrieve.models import TransformedQuery, TransformResult
from opiko.refine.models import (
    DroppedChunk as RefineDroppedChunk,
)
from opiko.refine.models import (
    RankedChunk,
    RefineResult,
)
from opiko.retrieve.models import EnrichedResult, SearchResponse
from opiko.route.models import RouteDecision

# --- Fixtures / builders -------------------------------------------------


def _make_settings() -> AsyncMock:
    settings = AsyncMock()
    # Plain attribute access (not awaited) — use a simple object instead.
    settings.embedding_model = "text-embedding-3-small"
    settings.retrieve_embedding_model = None
    settings.refine_rerank_provider = "cohere"
    return settings


def _make_enriched(score: float, content: str) -> EnrichedResult:
    return EnrichedResult(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        score=score,
        content=content,
        chunk_index=0,
        source="doc.md",
        file_type="markdown",
        content_hash="abc123",
    )


def _make_search_response(results: list[EnrichedResult]) -> SearchResponse:
    return SearchResponse(
        query_id=uuid.uuid4(),
        query_text="effective query",
        results=results,
        total_results=len(results),
        latency_ms=12.5,
        collection="default",
        top_k=5,
        score_threshold=0.3,
    )


def _make_refine_result(
    chunks: list[EnrichedResult],
    dropped: list[RefineDroppedChunk],
) -> RefineResult:
    ranked = [
        RankedChunk(
            chunk_id=c.chunk_id,
            document_id=c.document_id,
            content=c.content,
            original_score=c.score,
            rerank_score=0.9 - i * 0.1,
            rank=i + 1,
            chunk_index=c.chunk_index,
            source=c.source,
            file_type=c.file_type,
            is_compressed=False,
        )
        for i, c in enumerate(chunks)
    ]
    return RefineResult(
        query_text="q",
        input_count=len(chunks) + len(dropped),
        output_count=len(ranked),
        steps_applied=["min_length_filter", "rerank:cohere", "top_n:3"],
        ranked_chunks=ranked,
        latency_ms=3.2,
        dropped=dropped,
    )


def _build_runner(
    *,
    router: AsyncMock | None = None,
    pre_retrieve: AsyncMock | None = None,
    search_engine: AsyncMock | None = None,
    refine_pipeline: AsyncMock | None = None,
    pg_repo: AsyncMock | None = None,
    mongo_repo: AsyncMock | None = None,
) -> PipelineRunner:
    return PipelineRunner(
        router=router,
        pre_retrieve=pre_retrieve,
        search_engine=search_engine,
        refine_pipeline=refine_pipeline,
        settings=_make_settings(),
        pg_repo=pg_repo,
        mongo_repo=mongo_repo,
    )


def _happy_collaborators() -> tuple[AsyncMock, AsyncMock, AsyncMock, AsyncMock]:
    router = AsyncMock()
    router.route.return_value = RouteDecision(
        strategy="vector",
        confidence=0.92,
        collection="kb",
        reasoning="dense semantic query",
    )

    pre_retrieve = AsyncMock()
    pre_retrieve.run.return_value = TransformResult(
        original_query="orig query",
        queries=[
            TransformedQuery(
                original_text="orig query",
                transformed_text="rewritten query",
                strategy="rewrite",
            )
        ],
        latency_ms=4.0,
    )

    results = [_make_enriched(0.8, "first chunk"), _make_enriched(0.7, "second chunk")]
    search_engine = AsyncMock()
    search_engine.search.return_value = _make_search_response(results)

    dropped = [RefineDroppedChunk(chunk_id=uuid.uuid4(), reason="min_length")]
    refine_pipeline = AsyncMock()
    refine_pipeline.refine.return_value = _make_refine_result(results, dropped)

    return router, pre_retrieve, search_engine, refine_pipeline


# --- Tests ---------------------------------------------------------------


async def test_run_produces_four_ordered_ok_stages() -> None:
    router, pre_retrieve, search_engine, refine_pipeline = _happy_collaborators()
    runner = _build_runner(
        router=router,
        pre_retrieve=pre_retrieve,
        search_engine=search_engine,
        refine_pipeline=refine_pipeline,
    )

    run = await runner.run("orig query", PipelineRunConfig())

    assert [s.stage for s in run.stages] == [
        "route",
        "pre_retrieve",
        "retrieve",
        "refine",
    ]
    assert all(s.status == "ok" for s in run.stages)
    assert run.status == RunStatus.completed
    assert run.completed_at is not None
    assert run.total_latency_ms >= 0.0


async def test_refine_stage_maps_dropped_from_result() -> None:
    router, pre_retrieve, search_engine, refine_pipeline = _happy_collaborators()
    dropped_id = uuid.uuid4()
    results = [_make_enriched(0.8, "first chunk")]
    search_engine.search.return_value = _make_search_response(results)
    refine_pipeline.refine.return_value = _make_refine_result(
        results,
        [RefineDroppedChunk(chunk_id=dropped_id, reason="semantic_dedup")],
    )

    runner = _build_runner(
        router=router,
        pre_retrieve=pre_retrieve,
        search_engine=search_engine,
        refine_pipeline=refine_pipeline,
    )

    run = await runner.run("orig query", PipelineRunConfig())

    refine_stage = next(s for s in run.stages if isinstance(s, RefineStage))
    assert len(refine_stage.dropped) == 1
    assert refine_stage.dropped[0].chunk_id == dropped_id
    assert refine_stage.dropped[0].reason == "semantic_dedup"
    assert refine_stage.rerank_provider == "cohere"


async def test_empty_retrieve_short_circuits_and_skips_refine() -> None:
    router, pre_retrieve, search_engine, refine_pipeline = _happy_collaborators()
    search_engine.search.return_value = _make_search_response([])

    runner = _build_runner(
        router=router,
        pre_retrieve=pre_retrieve,
        search_engine=search_engine,
        refine_pipeline=refine_pipeline,
    )

    run = await runner.run("orig query", PipelineRunConfig())

    retrieve_stage = next(s for s in run.stages if isinstance(s, RetrieveStage))
    assert retrieve_stage.short_circuited is True
    assert retrieve_stage.hits == []

    refine_stage = next(s for s in run.stages if isinstance(s, RefineStage))
    assert refine_stage.status == "skipped"
    # refine collaborator must not be called when there is nothing to refine
    refine_pipeline.refine.assert_not_awaited()


async def test_router_failure_yields_partial_run() -> None:
    router, pre_retrieve, search_engine, refine_pipeline = _happy_collaborators()
    router.route.side_effect = RuntimeError("router boom")

    runner = _build_runner(
        router=router,
        pre_retrieve=pre_retrieve,
        search_engine=search_engine,
        refine_pipeline=refine_pipeline,
    )

    run = await runner.run("orig query", PipelineRunConfig())

    route_stage = next(s for s in run.stages if s.stage == "route")
    assert route_stage.status == "failed"
    assert route_stage.error is not None
    assert "router boom" in route_stage.error
    # The run still completes end-to-end and is partial.
    assert run.status == RunStatus.partial
    assert [s.stage for s in run.stages] == [
        "route",
        "pre_retrieve",
        "retrieve",
        "refine",
    ]


async def test_persistence_is_invoked_once_each() -> None:
    router, pre_retrieve, search_engine, refine_pipeline = _happy_collaborators()
    pg_repo = AsyncMock()
    mongo_repo = AsyncMock()

    runner = _build_runner(
        router=router,
        pre_retrieve=pre_retrieve,
        search_engine=search_engine,
        refine_pipeline=refine_pipeline,
        pg_repo=pg_repo,
        mongo_repo=mongo_repo,
    )

    run = await runner.run("orig query", PipelineRunConfig())

    pg_repo.insert.assert_awaited_once_with(run)
    mongo_repo.upsert.assert_awaited_once_with(run.id, run.stages)


async def test_persistence_failure_does_not_propagate() -> None:
    router, pre_retrieve, search_engine, refine_pipeline = _happy_collaborators()
    pg_repo = AsyncMock()
    pg_repo.insert.side_effect = RuntimeError("pg down")
    mongo_repo = AsyncMock()
    mongo_repo.upsert.side_effect = RuntimeError("mongo down")

    runner = _build_runner(
        router=router,
        pre_retrieve=pre_retrieve,
        search_engine=search_engine,
        refine_pipeline=refine_pipeline,
        pg_repo=pg_repo,
        mongo_repo=mongo_repo,
    )

    # Must not raise despite both persistence backends failing.
    run = await runner.run("orig query", PipelineRunConfig())
    assert run.status == RunStatus.completed


async def test_none_router_skips_route_stage() -> None:
    _, pre_retrieve, search_engine, refine_pipeline = _happy_collaborators()

    runner = _build_runner(
        router=None,
        pre_retrieve=pre_retrieve,
        search_engine=search_engine,
        refine_pipeline=refine_pipeline,
    )

    run = await runner.run("orig query", PipelineRunConfig())

    route_stage = next(s for s in run.stages if s.stage == "route")
    assert route_stage.status == "skipped"
    # None router skip should not make the run partial.
    assert run.status == RunStatus.completed


def test_pytest_collected() -> None:
    # Sentinel to ensure the module imports cleanly under non-asyncio runs.
    assert PipelineRunner is not None


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
