"""Tests for multi-stage reranking in the refine pipeline."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, patch

import pytest

from opiko.refine.models import RefineConfig, RerankStage
from opiko.refine.pipeline import RefinePipeline
from opiko.shared.config import OpiKoSettings
from tests.unit.refine.conftest import make_enriched_result


def _make_settings(**overrides: object) -> OpiKoSettings:
    defaults = {
        "refine_filter_enabled": False,
        "refine_rerank_enabled": False,
        "refine_compress_enabled": False,
        "refine_merge_enabled": False,
        "refine_entity_boost_enabled": False,
    }
    defaults.update(overrides)
    return OpiKoSettings(**defaults)


class TestMultiStageRerank:
    """Verify multi-stage reranking cascade."""

    @patch("opiko.refine.pipeline.get_reranker")
    async def test_two_stage_cascade(self, mock_get_reranker: AsyncMock) -> None:
        """Two stages should cascade, each narrowing the result set."""
        chunks = [
            make_enriched_result(content=f"Chunk {i}", score=0.5 + i * 0.1)
            for i in range(5)
        ]

        # Stage 1: returns all chunks with new scores, keeps top 3
        stage1_reranker = AsyncMock()
        stage1_scores = [(c, 1.0 - i * 0.1) for i, c in enumerate(chunks)]
        stage1_reranker.rerank.return_value = stage1_scores

        # Stage 2: returns top 3 with new scores, keeps top 2
        stage2_reranker = AsyncMock()

        async def stage2_rerank(query: str, items: list) -> list:
            return [(c, 0.5 + i * 0.2) for i, c in enumerate(items)]

        stage2_reranker.rerank = stage2_rerank

        mock_get_reranker.side_effect = [stage1_reranker, stage2_reranker]

        cfg = RefineConfig(
            filter_enabled=False,
            rerank_enabled=False,
            rerank_stages=[
                RerankStage(provider="cohere", top_n=3),
                RerankStage(provider="cross_encoder", top_n=2),
            ],
            top_n=10,
            compress_enabled=False,
        )

        settings = _make_settings()
        pipeline = RefinePipeline(settings=settings)
        result = await pipeline.refine("test query", chunks, config=cfg)

        assert result.output_count == 2
        assert "rerank:cohere:3" in result.steps_applied
        assert "rerank:cross_encoder:2" in result.steps_applied

    @patch("opiko.refine.pipeline.get_reranker")
    async def test_single_stage_backward_compat(
        self, mock_get_reranker: AsyncMock
    ) -> None:
        """When rerank_stages is None, single reranker path still works."""
        chunks = [
            make_enriched_result(content=f"Chunk {i}", score=0.5 + i * 0.1)
            for i in range(3)
        ]

        reranker = AsyncMock()
        reranker.rerank.return_value = [
            (c, 1.0 - i * 0.1) for i, c in enumerate(chunks)
        ]
        mock_get_reranker.return_value = reranker

        cfg = RefineConfig(
            filter_enabled=False,
            rerank_enabled=True,
            rerank_provider="cohere",
            rerank_stages=None,
            top_n=2,
            compress_enabled=False,
        )

        settings = _make_settings(refine_rerank_provider="cohere")
        pipeline = RefinePipeline(settings=settings)
        result = await pipeline.refine("test query", chunks, config=cfg)

        assert result.output_count == 2
        assert any("rerank:cohere" in s for s in result.steps_applied)
        # Should NOT have multi-stage format
        assert not any(":3" in s or ":2" in s for s in result.steps_applied if "top_n" not in s)

    @patch("opiko.refine.pipeline.get_reranker")
    async def test_stages_override_single_reranker(
        self, mock_get_reranker: AsyncMock
    ) -> None:
        """rerank_stages takes precedence over rerank_enabled single reranker."""
        chunks = [make_enriched_result(content="Text", score=0.8)]

        reranker = AsyncMock()
        reranker.rerank.return_value = [(chunks[0], 0.9)]
        mock_get_reranker.return_value = reranker

        cfg = RefineConfig(
            filter_enabled=False,
            rerank_enabled=True,  # Would normally trigger single reranker
            rerank_provider="cohere",
            rerank_stages=[RerankStage(provider="cross_encoder", top_n=1)],
            top_n=5,
            compress_enabled=False,
        )

        settings = _make_settings()
        pipeline = RefinePipeline(settings=settings)
        result = await pipeline.refine("test", chunks, config=cfg)

        # Multi-stage path should have been used
        assert "rerank:cross_encoder:1" in result.steps_applied
        # Single reranker format should NOT appear
        assert "rerank:cohere" not in result.steps_applied
