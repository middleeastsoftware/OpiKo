"""GraphEnricher — 4 retrieval strategies for Knowledge Graph context."""

from __future__ import annotations

import asyncio
import time

from loguru import logger

from opiko.graph.client import GraphClient
from opiko.graph.gliner import GLiNERLinker
from opiko.graph.models import GraphEnricherOutput, GraphMode
from opiko.graph.prompt import build_context_string
from opiko.retrieve.models import EnrichedResult

# Fixed hop depths — not configurable.
_QUERY_HOPS = 2
_CHUNK_HOPS = 1


class GraphEnricher:
    """Orchestrates graph retrieval using one of four strategies.

    Parameters
    ----------
    client:
        Async Neo4j reader.
    linker:
        GLiNER entity linker.
    default_mode:
        System-wide default when no explicit mode is passed to :meth:`enrich`.
    """

    def __init__(
        self,
        client: GraphClient,
        linker: GLiNERLinker,
        default_mode: GraphMode = GraphMode.PARALLEL_HYBRID,
    ) -> None:
        self._client = client
        self._linker = linker
        self.default_mode = default_mode

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    async def enrich(
        self,
        query: str,
        results: list[EnrichedResult],
        mode: GraphMode | None = None,
    ) -> GraphEnricherOutput:
        """Run graph enrichment and return context for the RAG pipeline.

        On any failure an empty :class:`GraphEnricherOutput` is returned
        so the pipeline can continue without graph context.
        """
        effective_mode = mode or self.default_mode
        t0 = time.perf_counter()

        try:
            if effective_mode == GraphMode.PARALLEL_HYBRID:
                output = await self._parallel_hybrid(query, results)
            elif effective_mode == GraphMode.CHUNK_ENRICHMENT:
                output = await self._chunk_enrichment(results)
            elif effective_mode == GraphMode.QUERY_FALLBACK:
                output = await self._query_fallback(query, results)
            elif effective_mode == GraphMode.QUERY_ENRICHMENT:
                output = await self._query_enrichment(query)
            else:
                output = GraphEnricherOutput(mode_used=effective_mode)
        except Exception:
            logger.exception("GraphEnricher failed (mode={})", effective_mode.value)
            return GraphEnricherOutput(mode_used=effective_mode)

        latency_ms = (time.perf_counter() - t0) * 1000
        output = output.model_copy(update={"latency_ms": latency_ms})

        logger.info(
            "GraphEnricher complete: mode={}, entities={}, relations={}, latency={:.1f}ms",
            output.mode_used.value,
            output.entities_found,
            output.relations_found,
            latency_ms,
        )
        return output

    # ------------------------------------------------------------------
    # Strategy: PARALLEL_HYBRID
    # ------------------------------------------------------------------

    async def _parallel_hybrid(
        self,
        query: str,
        results: list[EnrichedResult],
    ) -> GraphEnricherOutput:
        query_task = self._run_query_enrichment(query, hops=_QUERY_HOPS)
        chunk_task = self._run_chunk_enrichment(results, hops=_CHUNK_HOPS)

        query_result, chunk_result = await asyncio.gather(
            query_task, chunk_task, return_exceptions=True,
        )

        # Unpack query result (or treat exception as empty)
        if isinstance(query_result, BaseException):
            logger.warning("PARALLEL_HYBRID query enrichment failed: {}", query_result)
            q_ctx, q_ent, q_rel = None, 0, 0
        else:
            q_ctx, q_ent, q_rel = query_result

        # Unpack chunk result (or treat exception as empty)
        if isinstance(chunk_result, BaseException):
            logger.warning("PARALLEL_HYBRID chunk enrichment failed: {}", chunk_result)
            c_ctxs, c_ent, c_rel = {}, 0, 0
        else:
            c_ctxs, c_ent, c_rel = chunk_result

        return GraphEnricherOutput(
            query_graph_context=q_ctx,
            chunk_graph_contexts=c_ctxs,
            mode_used=GraphMode.PARALLEL_HYBRID,
            entities_found=q_ent + c_ent,
            relations_found=q_rel + c_rel,
        )

    # ------------------------------------------------------------------
    # Strategy: CHUNK_ENRICHMENT
    # ------------------------------------------------------------------

    async def _chunk_enrichment(
        self,
        results: list[EnrichedResult],
    ) -> GraphEnricherOutput:
        chunk_ctxs, ent_count, rel_count = await self._run_chunk_enrichment(
            results, hops=_CHUNK_HOPS,
        )
        return GraphEnricherOutput(
            query_graph_context=None,
            chunk_graph_contexts=chunk_ctxs,
            mode_used=GraphMode.CHUNK_ENRICHMENT,
            entities_found=ent_count,
            relations_found=rel_count,
        )

    # ------------------------------------------------------------------
    # Strategy: QUERY_FALLBACK
    # ------------------------------------------------------------------

    async def _query_fallback(
        self,
        query: str,
        results: list[EnrichedResult],
    ) -> GraphEnricherOutput:
        q_ctx, q_ent, q_rel = await self._run_query_enrichment(
            query, hops=_QUERY_HOPS,
        )

        # Fallback triggers on zero RELATIONS, not zero entities
        if q_rel == 0:
            logger.info(
                "QUERY_FALLBACK: query returned 0 relations — falling back to chunk enrichment"
            )
            chunk_ctxs, c_ent, c_rel = await self._run_chunk_enrichment(
                results, hops=_CHUNK_HOPS,
            )
            return GraphEnricherOutput(
                query_graph_context=None,
                chunk_graph_contexts=chunk_ctxs,
                mode_used=GraphMode.QUERY_FALLBACK,
                entities_found=c_ent,
                relations_found=c_rel,
            )

        return GraphEnricherOutput(
            query_graph_context=q_ctx,
            chunk_graph_contexts={},
            mode_used=GraphMode.QUERY_FALLBACK,
            entities_found=q_ent,
            relations_found=q_rel,
        )

    # ------------------------------------------------------------------
    # Strategy: QUERY_ENRICHMENT
    # ------------------------------------------------------------------

    async def _query_enrichment(self, query: str) -> GraphEnricherOutput:
        q_ctx, ent_count, rel_count = await self._run_query_enrichment(
            query, hops=_QUERY_HOPS,
        )
        return GraphEnricherOutput(
            query_graph_context=q_ctx,
            chunk_graph_contexts={},
            mode_used=GraphMode.QUERY_ENRICHMENT,
            entities_found=ent_count,
            relations_found=rel_count,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _run_query_enrichment(
        self, query: str, hops: int,
    ) -> tuple[str | None, int, int]:
        """Detect entities in *query* and retrieve their Neo4j context.

        Returns ``(context_string | None, entity_count, relation_count)``.
        """
        detected = await self._linker.detect_async(query)
        if not detected:
            return None, 0, 0

        entity_pairs = [(e.text, e.node_type) for e in detected]
        found_entities, relations = await self._client.get_context_for_entities(
            entity_pairs, hops=hops,
        )
        if not found_entities and not relations:
            return None, 0, 0

        ctx = build_context_string(found_entities, relations)
        return ctx or None, len(found_entities), len(relations)

    async def _enrich_single_chunk(
        self, result: EnrichedResult, hops: int,
    ) -> tuple[str, str | None, int, int]:
        """Enrich a single chunk. Returns (chunk_id, context, ent_count, rel_count)."""
        if not result.content or not result.content.strip():
            return str(result.chunk_id), None, 0, 0

        detected = await self._linker.detect_async(result.content)
        if not detected:
            return str(result.chunk_id), None, 0, 0

        entity_pairs = [(e.text, e.node_type) for e in detected]
        found_entities, relations = await self._client.get_context_for_entities(
            entity_pairs, hops=hops,
        )
        if not found_entities and not relations:
            return str(result.chunk_id), None, 0, 0

        ctx = build_context_string(found_entities, relations)
        return str(result.chunk_id), ctx or None, len(found_entities), len(relations)

    async def _run_chunk_enrichment(
        self, results: list[EnrichedResult], hops: int,
    ) -> tuple[dict[str, str], int, int]:
        """Detect entities per chunk and retrieve their Neo4j context.

        All chunks are processed concurrently via ``asyncio.gather``.
        Returns ``(chunk_id_to_context, total_entities, total_relations)``.
        """
        if not results:
            return {}, 0, 0

        tasks = [self._enrich_single_chunk(r, hops) for r in results]
        outcomes = await asyncio.gather(*tasks, return_exceptions=True)

        chunk_ctxs: dict[str, str] = {}
        total_ent = 0
        total_rel = 0

        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                logger.warning("Chunk enrichment failed for one chunk: {}", outcome)
                continue
            chunk_id, ctx, ent_count, rel_count = outcome
            if ctx:
                chunk_ctxs[chunk_id] = ctx
                total_ent += ent_count
                total_rel += rel_count

        return chunk_ctxs, total_ent, total_rel
