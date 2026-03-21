"""RefinePipeline — orchestrates filtering, reranking, and result ranking."""

from __future__ import annotations

import time
import uuid
from typing import TYPE_CHECKING

from loguru import logger
from opentelemetry import trace

from opiko.refine.filters.dedup import HashDedup, SemanticDedup
from opiko.refine.filters.quality import MinLengthFilter
from opiko.refine.models import RankedChunk, RefineConfig, RefineResult
from opiko.refine.rerankers.base import BaseReranker
from opiko.refine.rerankers.factory import get_reranker
from opiko.retrieve.models import EnrichedResult

if TYPE_CHECKING:
    from opiko.shared.config import OpiKoSettings
    from opiko.shared.credentials import CredentialResolver
    from opiko.shared.settings_resolver import SettingsResolver

tracer = trace.get_tracer(__name__)


class RefinePipeline:
    """Orchestrates post-retrieval filtering, reranking, and ranking.

    Pipeline steps (each can be toggled via RefineConfig or settings):
        1. Quality filter — drop chunks below min length / score
        2. Hash dedup — exact content_hash dedup
        3. Semantic dedup — embedding cosine-similarity dedup
        4. Rerank — re-score chunks with a cross-encoder / API model
        5. Top-N cut — return only the top N results
    """

    def __init__(
        self,
        settings: OpiKoSettings | SettingsResolver,
        resolver: CredentialResolver | None = None,
    ) -> None:
        self._settings = settings
        self._resolver = resolver

    async def _build_reranker(
        self,
        config: RefineConfig,
    ) -> BaseReranker | None:
        """Build a reranker from config, or None if disabled."""
        if not config.rerank_enabled:
            return None

        provider = config.rerank_provider or self._settings.refine_rerank_provider
        kwargs: dict[str, object] = {}
        if config.rerank_model:
            kwargs["model"] = config.rerank_model

        return await get_reranker(
            provider=provider,
            settings=self._settings,
            resolver=self._resolver,
            **kwargs,
        )

    def _build_config(self, override: RefineConfig | None = None) -> RefineConfig:
        """Merge caller overrides with global settings."""
        if override is not None:
            return override

        return RefineConfig(
            filter_enabled=self._settings.refine_filter_enabled,
            dedup_hash=True,
            dedup_semantic=True,
            dedup_threshold=self._settings.refine_dedup_semantic_threshold,
            min_chunk_length=self._settings.refine_min_chunk_length,
            rerank_enabled=self._settings.refine_rerank_enabled,
            rerank_provider=self._settings.refine_rerank_provider,
            rerank_model=self._settings.refine_rerank_model,
            top_n=self._settings.refine_top_n,
            rerank_threshold=self._settings.refine_rerank_threshold,
            compress_enabled=self._settings.refine_compress_enabled,
            compress_provider=self._settings.refine_compress_provider,
            compress_model=self._settings.refine_compress_model,
        )

    async def refine(
        self,
        query_text: str,
        chunks: list[EnrichedResult],
        config: RefineConfig | None = None,
    ) -> RefineResult:
        """Run the full refine pipeline.

        Args:
            query_text: The original search query (needed for reranking).
            chunks: Enriched results from the retrieve module.
            config: Optional per-request overrides; uses global settings if None.

        Returns:
            A ``RefineResult`` with ranked chunks and pipeline metadata.
        """
        start = time.perf_counter()
        cfg = self._build_config(config)
        steps_applied: list[str] = []
        working = list(chunks)

        with tracer.start_as_current_span("refine.pipeline") as span:
            span.set_attribute("input_count", len(chunks))
            span.set_attribute("rerank_enabled", cfg.rerank_enabled)
            span.set_attribute("filter_enabled", cfg.filter_enabled)

            # ---- Step 1: Quality filters ----
            if cfg.filter_enabled:
                min_len = MinLengthFilter(cfg.min_chunk_length)
                working = min_len(working)
                steps_applied.append("min_length_filter")

            # ---- Step 2: Hash dedup ----
            if cfg.filter_enabled and cfg.dedup_hash:
                hash_dedup = HashDedup()
                working = hash_dedup(working)
                steps_applied.append("hash_dedup")

            # ---- Step 3: Semantic dedup ----
            if cfg.filter_enabled and cfg.dedup_semantic:
                sem_dedup = SemanticDedup(threshold=cfg.dedup_threshold)
                working = sem_dedup(working)
                steps_applied.append("semantic_dedup")

            # ---- Step 4: Rerank ----
            reranker = await self._build_reranker(cfg)
            rerank_scores: dict[uuid.UUID, float] = {}
            if reranker is not None and working:
                scored_pairs = await reranker.rerank(query_text, working)

                # Apply rerank threshold if set
                if cfg.rerank_threshold is not None:
                    scored_pairs = [
                        (chunk, score)
                        for chunk, score in scored_pairs
                        if score >= cfg.rerank_threshold
                    ]

                # Rebuild working list in reranked order
                working = [chunk for chunk, _ in scored_pairs]
                rerank_scores = {
                    chunk.chunk_id: score for chunk, score in scored_pairs
                }
                steps_applied.append(
                    f"rerank:{cfg.rerank_provider or self._settings.refine_rerank_provider}"
                )

            # ---- Step 5: Top-N cut ----
            working = working[: cfg.top_n]
            steps_applied.append(f"top_n:{cfg.top_n}")

            # ---- Build ranked output ----
            ranked_chunks: list[RankedChunk] = []
            for rank, chunk in enumerate(working, start=1):
                ranked_chunks.append(
                    RankedChunk(
                        chunk_id=chunk.chunk_id,
                        document_id=chunk.document_id,
                        content=chunk.content,
                        original_score=chunk.score,
                        rerank_score=rerank_scores.get(chunk.chunk_id),
                        rank=rank,
                        chunk_index=chunk.chunk_index,
                        source=chunk.source,
                        file_type=chunk.file_type,
                        section_title=chunk.section_title,
                        page_number=chunk.page_number,
                        summary=chunk.summary,
                        entities=chunk.entities,
                        keywords=chunk.keywords,
                        is_compressed=False,
                        compressed_content=None,
                    )
                )

            elapsed = (time.perf_counter() - start) * 1000
            span.set_attribute("output_count", len(ranked_chunks))
            span.set_attribute("latency_ms", elapsed)

            result = RefineResult(
                query_text=query_text,
                input_count=len(chunks),
                output_count=len(ranked_chunks),
                steps_applied=steps_applied,
                ranked_chunks=ranked_chunks,
                latency_ms=elapsed,
            )

            logger.info(
                "Refine completed: {input} -> {output} chunks in {ms:.1f}ms | steps={steps}",
                input=len(chunks),
                output=len(ranked_chunks),
                ms=elapsed,
                steps=steps_applied,
            )

            return result
