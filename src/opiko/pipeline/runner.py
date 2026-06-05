"""PipelineRunner — orchestrates route -> pre_retrieve -> retrieve -> refine.

The runner reuses the SAME engine wiring as the ``/retrieve/search`` endpoint
(see ``opiko.api.routers.retrieve``) but, instead of building an API response,
it captures each step as a typed :class:`~opiko.pipeline.models.Stage` trace and
assembles a :class:`~opiko.pipeline.models.PipelineRun`.

Design notes
------------
* Stages execute strictly in order; each is independently timed with
  ``time.perf_counter()`` and wrapped so a collaborator failure becomes a
  ``failed`` stage (with ``error`` set) rather than aborting the whole run.
* Multi-query handling is intentionally SIMPLE for v1: when pre_retrieve emits
  more than one transformed query we run a single vector search over the FIRST
  transformed query and record the multi-query count / RRF intent in the
  trace. The full RRF merge in ``retrieve.py`` is out of scope for the runner.
* Persistence (PG header + Mongo stages) is best-effort — failures are logged
  and never propagate, mirroring OpiKo's "audit failures never propagate"
  convention.

Generation and evaluation are out of scope here.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from loguru import logger

from opiko.pipeline.models import (
    DroppedChunk,
    PipelineRun,
    PipelineRunConfig,
    PreRetrieveStage,
    RankedChunkTrace,
    RefineStage,
    RetrieveHit,
    RetrieveStage,
    RouteStage,
    RunStatus,
    Stage,
    StageStatus,
)
from opiko.refine.models import RefineConfig, RefineResult
from opiko.retrieve.models import EnrichedResult, SearchQuery, SearchResponse
from opiko.route.models import RouteDecision

if TYPE_CHECKING:
    from opiko.pipeline.repositories.mongo_trace import MongoTraceRepo
    from opiko.pipeline.repositories.pg_run import PgPipelineRunRepo
    from opiko.pre_retrieve.pipeline import PreRetrievePipeline
    from opiko.refine.pipeline import RefinePipeline
    from opiko.retrieve.engine import SearchEngine
    from opiko.retrieve.hybrid import HybridSearchEngine
    from opiko.route.base import BaseRouter
    from opiko.shared.config import OpiKoSettings
    from opiko.shared.settings_resolver import SettingsResolver

_PREVIEW_LEN = 160


class PipelineRunner:
    """Run the retrieval pipeline and capture a typed per-stage trace.

    Collaborators are injected so the runner is unit-testable with mocks. The
    PG and Mongo repos are optional; when both are provided the assembled run
    is persisted (header to PG, stages to Mongo) on a best-effort basis.
    """

    def __init__(
        self,
        *,
        router: BaseRouter | None,
        pre_retrieve: PreRetrievePipeline | None,
        search_engine: SearchEngine | HybridSearchEngine,
        refine_pipeline: RefinePipeline,
        settings: OpiKoSettings | SettingsResolver,
        pg_repo: PgPipelineRunRepo | None = None,
        mongo_repo: MongoTraceRepo | None = None,
    ) -> None:
        self._router = router
        self._pre_retrieve = pre_retrieve
        self._search_engine = search_engine
        self._refine_pipeline = refine_pipeline
        self._settings = settings
        self._pg_repo = pg_repo
        self._mongo_repo = mongo_repo

    async def run(self, query: str, config: PipelineRunConfig) -> PipelineRun:
        """Execute the pipeline for *query* and return the assembled run."""
        run_start = time.perf_counter()
        created_at = datetime.now(UTC)
        stages: list[Stage] = []

        # ---- Stage 1: route ----
        route_stage, routed_collection = await self._run_route(query)
        stages.append(route_stage)

        # ---- Stage 2: pre_retrieve ----
        pre_stage, search_text = await self._run_pre_retrieve(query)
        stages.append(pre_stage)

        # ---- Stage 3: retrieve ----
        effective_collection = config.collection or routed_collection
        retrieve_stage, response = await self._run_retrieve(
            search_text, config, effective_collection
        )
        stages.append(retrieve_stage)

        # ---- Stage 4: refine ----
        results = response.results if response is not None else []
        refine_stage = await self._run_refine(query, results, config)
        stages.append(refine_stage)

        # ---- Assemble run ----
        completed_at = datetime.now(UTC)
        total_latency_ms = (time.perf_counter() - run_start) * 1000
        status = self._overall_status(stages)
        run = PipelineRun(
            query=query,
            collection=effective_collection,
            status=status,
            created_at=created_at,
            completed_at=completed_at,
            total_latency_ms=total_latency_ms,
            config=config.model_dump(),
            stages=stages,
            search_log_id=response.query_id if response is not None else None,
            refine_log_id=None,
        )

        await self._persist(run)
        return run

    # ------------------------------------------------------------------
    # Stage runners
    # ------------------------------------------------------------------

    async def _run_route(self, query: str) -> tuple[RouteStage, str | None]:
        """Run the routing stage; return the stage trace and routed collection."""
        if self._router is None:
            return (
                RouteStage(
                    status=StageStatus.skipped,
                    latency_ms=0.0,
                    summary="routing disabled",
                ),
                None,
            )

        start = time.perf_counter()
        try:
            decision: RouteDecision = await self._router.route(query)
        except Exception as exc:
            logger.opt(exception=True).warning("Route stage failed")
            return (
                RouteStage(
                    status=StageStatus.failed,
                    latency_ms=(time.perf_counter() - start) * 1000,
                    summary="route failed",
                    error=str(exc),
                ),
                None,
            )

        latency_ms = (time.perf_counter() - start) * 1000
        summary = f"router → {decision.strategy} ({decision.confidence:.2f})"
        return (
            RouteStage(
                status=StageStatus.ok,
                latency_ms=latency_ms,
                summary=summary,
                strategy=decision.strategy,
                confidence=decision.confidence,
                collection=decision.collection,
                reasoning=decision.reasoning,
            ),
            decision.collection,
        )

    async def _run_pre_retrieve(self, query: str) -> tuple[PreRetrieveStage, str]:
        """Run the pre-retrieval stage; return the stage and effective search text."""
        if self._pre_retrieve is None:
            return (
                PreRetrieveStage(
                    status=StageStatus.skipped,
                    latency_ms=0.0,
                    summary="pre-retrieve disabled",
                    original_query=query,
                    transformed_queries=[query],
                ),
                query,
            )

        start = time.perf_counter()
        try:
            result = await self._pre_retrieve.run(query)
        except Exception as exc:
            logger.opt(exception=True).warning("Pre-retrieve stage failed")
            return (
                PreRetrieveStage(
                    status=StageStatus.failed,
                    latency_ms=(time.perf_counter() - start) * 1000,
                    summary="pre-retrieve failed",
                    error=str(exc),
                    original_query=query,
                    transformed_queries=[query],
                ),
                # Fall back to the original query so retrieval still runs.
                query,
            )

        latency_ms = (time.perf_counter() - start) * 1000
        transformed = [q.transformed_text for q in result.queries]
        technique = result.queries[0].strategy if result.queries else None
        multi_count = len(result.queries)
        rrf_used = multi_count > 1
        # v1 simplification: use the FIRST transformed query for the single
        # vector search. Multi-query RRF (as in retrieve.py) is out of scope.
        search_text = transformed[0] if transformed else query

        if rrf_used:
            summary = f"multi-query x{multi_count} · RRF"
        elif technique:
            summary = technique
        else:
            summary = "no transform"

        return (
            PreRetrieveStage(
                status=StageStatus.ok,
                latency_ms=latency_ms,
                summary=summary,
                original_query=query,
                transformed_queries=transformed,
                technique=technique,
                multi_query_count=multi_count,
                rrf_used=rrf_used,
            ),
            search_text,
        )

    async def _run_retrieve(
        self,
        search_text: str,
        config: PipelineRunConfig,
        collection: str | None,
    ) -> tuple[RetrieveStage, SearchResponse | None]:
        """Run a single vector search; return the stage trace and the response."""
        embedding_model = (
            getattr(self._settings, "retrieve_embedding_model", None)
            or self._settings.embedding_model
        )
        start = time.perf_counter()
        try:
            response = await self._search_engine.search(
                SearchQuery(
                    text=search_text,
                    top_k=config.top_k,
                    score_threshold=config.score_threshold,
                    collection=collection,
                )
            )
        except Exception as exc:
            logger.opt(exception=True).warning("Retrieve stage failed")
            return (
                RetrieveStage(
                    status=StageStatus.failed,
                    latency_ms=(time.perf_counter() - start) * 1000,
                    summary="retrieve failed",
                    error=str(exc),
                    top_k=config.top_k,
                    score_threshold=config.score_threshold,
                    embedding_model=embedding_model,
                    short_circuited=False,
                ),
                None,
            )

        latency_ms = (time.perf_counter() - start) * 1000
        hits = [self._to_hit(r) for r in response.results]
        short_circuited = len(hits) == 0
        summary = (
            f"{len(hits)} hits · top {hits[0].score:.3f}" if hits else "0 hits"
        )

        return (
            RetrieveStage(
                status=StageStatus.ok,
                latency_ms=latency_ms,
                summary=summary,
                top_k=config.top_k,
                score_threshold=config.score_threshold,
                hits=hits,
                embedding_model=embedding_model,
                short_circuited=short_circuited,
            ),
            response,
        )

    async def _run_refine(
        self,
        query: str,
        results: list[EnrichedResult],
        config: PipelineRunConfig,
    ) -> RefineStage:
        """Run the refine stage; return the stage trace."""
        if not config.rerank_enabled:
            return RefineStage(
                status=StageStatus.skipped,
                latency_ms=0.0,
                summary="refine disabled",
            )

        if not results:
            # Nothing to refine — short-circuited upstream.
            return RefineStage(
                status=StageStatus.skipped,
                latency_ms=0.0,
                summary="no results to refine",
            )

        start = time.perf_counter()
        try:
            # refine's top-N is intentionally decoupled from retrieve's top_k:
            # retrieve fetches top_k candidates, refine reranks and keeps the
            # configured refine_top_n (default 3), so the trim is observable.
            refine_top_n = getattr(self._settings, "refine_top_n", config.top_k)
            refine_result: RefineResult = await self._refine_pipeline.refine(
                query_text=query,
                chunks=results,
                config=RefineConfig(
                    rerank_enabled=config.rerank_enabled,
                    top_n=refine_top_n,
                ),
            )
        except Exception as exc:
            logger.opt(exception=True).warning("Refine stage failed")
            return RefineStage(
                status=StageStatus.failed,
                latency_ms=(time.perf_counter() - start) * 1000,
                summary="refine failed",
                error=str(exc),
            )

        latency_ms = (time.perf_counter() - start) * 1000
        ranked = [
            RankedChunkTrace(
                chunk_id=rc.chunk_id,
                original_score=rc.original_score,
                rerank_score=rc.rerank_score,
                rank=rc.rank,
            )
            for rc in refine_result.ranked_chunks
        ]
        dropped = [
            DroppedChunk(chunk_id=d.chunk_id, reason=d.reason)
            for d in refine_result.dropped
        ]
        provider = self._infer_rerank_provider(refine_result)
        summary = (
            f"{refine_result.input_count} → {refine_result.output_count} · "
            f"{provider or 'no-rerank'}"
        )
        return RefineStage(
            status=StageStatus.ok,
            latency_ms=latency_ms,
            summary=summary,
            steps_applied=refine_result.steps_applied,
            ranked=ranked,
            dropped=dropped,
            rerank_provider=provider,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _to_hit(result: EnrichedResult) -> RetrieveHit:
        return RetrieveHit(
            chunk_id=result.chunk_id,
            document_id=result.document_id,
            score=result.score,
            preview=result.content[:_PREVIEW_LEN],
            source=result.source,
            chunk_index=result.chunk_index,
        )

    def _infer_rerank_provider(self, result: RefineResult) -> str | None:
        """Best-effort rerank provider for the trace.

        ``RefineResult`` does not carry the provider directly; if any rerank
        step ran, surface the configured provider, else ``None``.
        """
        if any(s.startswith("rerank") for s in result.steps_applied):
            return getattr(self._settings, "refine_rerank_provider", None)
        return None

    @staticmethod
    def _overall_status(stages: list[Stage]) -> RunStatus:
        """Derive the overall run status from per-stage outcomes.

        * ``failed`` — a hard-failing route or retrieve stage (no usable path).
        * ``partial`` — at least one stage failed but at least one succeeded.
        * ``completed`` — every stage is ``ok`` or ``skipped``.
        """
        by_stage = {s.stage: s.status for s in stages}
        route_failed = by_stage.get("route") == StageStatus.failed
        retrieve_failed = by_stage.get("retrieve") == StageStatus.failed

        any_failed = any(s.status == StageStatus.failed for s in stages)
        any_ok = any(s.status == StageStatus.ok for s in stages)

        if (route_failed or retrieve_failed) and not any_ok:
            return RunStatus.failed
        if any_failed:
            return RunStatus.partial
        return RunStatus.completed

    async def _persist(self, run: PipelineRun) -> None:
        """Persist the run header (PG) and stage payloads (Mongo).

        Best-effort: persistence failures are logged and never propagate.
        """
        if self._pg_repo is not None:
            try:
                await self._pg_repo.insert(run)
            except Exception:
                logger.opt(exception=True).warning(
                    "Failed to persist pipeline run header to PG"
                )

        if self._mongo_repo is not None:
            try:
                await self._mongo_repo.upsert(run.id, run.stages)
            except Exception:
                logger.opt(exception=True).warning(
                    "Failed to persist pipeline stages to Mongo"
                )


__all__: list[str] = ["PipelineRunner"]
