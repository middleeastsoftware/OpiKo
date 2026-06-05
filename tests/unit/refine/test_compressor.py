"""Tests for LLM-based context compression."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from opiko.refine.compressor import LLMCompressor
from opiko.refine.models import RefineConfig
from opiko.refine.pipeline import RefinePipeline
from opiko.shared.config import OpiKoSettings
from tests.unit.refine.conftest import make_enriched_result


class TestLLMCompressor:
    """Verify the LLMCompressor unit."""

    async def test_compress_calls_llm(self) -> None:
        """Compress should call the LLM client with a structured prompt."""
        mock_client = AsyncMock()
        mock_client.complete.return_value = "Relevant sentence only."

        compressor = LLMCompressor(mock_client)
        result = await compressor.compress(
            "What is X?", "Sentence A. Sentence about X. Sentence C."
        )

        assert result == "Relevant sentence only."
        mock_client.complete.assert_called_once()
        call_prompt = mock_client.complete.call_args[0][0]
        assert "What is X?" in call_prompt
        assert "Sentence A." in call_prompt

    async def test_compress_returns_llm_output(self) -> None:
        """The raw LLM output is returned without modification."""
        mock_client = AsyncMock()
        mock_client.complete.return_value = "  Trimmed output  "

        compressor = LLMCompressor(mock_client)
        result = await compressor.compress("query", "passage")
        assert result == "  Trimmed output  "


class TestCompressionInPipeline:
    """Verify compression step within the full refine pipeline."""

    @patch("opiko.generate.llm.factory.get_llm_client")
    async def test_compression_applied(self, mock_factory: AsyncMock) -> None:
        """When compress_enabled, chunks get compressed content."""
        mock_client = AsyncMock()
        mock_client.complete.return_value = "Compressed text."
        mock_factory.return_value = mock_client

        chunks = [
            make_enriched_result(content="Long passage about topic.", score=0.9),
        ]
        cfg = RefineConfig(
            filter_enabled=False,
            rerank_enabled=False,
            top_n=5,
            compress_enabled=True,
            compress_model="gpt-4o-mini",
        )
        settings = OpiKoSettings(
            refine_filter_enabled=False,
            refine_rerank_enabled=False,
            refine_compress_enabled=True,
        )
        pipeline = RefinePipeline(settings=settings)
        result = await pipeline.refine("my query", chunks, config=cfg)

        assert len(result.ranked_chunks) == 1
        rc = result.ranked_chunks[0]
        assert rc.is_compressed is True
        assert rc.compressed_content == "Compressed text."
        assert "compress" in result.steps_applied

    async def test_compression_disabled_skip(self) -> None:
        """When compress_enabled=False, no compression occurs."""
        chunks = [
            make_enriched_result(content="Some content.", score=0.9),
        ]
        cfg = RefineConfig(
            filter_enabled=False,
            rerank_enabled=False,
            top_n=5,
            compress_enabled=False,
        )
        settings = OpiKoSettings(
            refine_filter_enabled=False,
            refine_rerank_enabled=False,
            refine_compress_enabled=False,
        )
        pipeline = RefinePipeline(settings=settings)
        result = await pipeline.refine("query", chunks, config=cfg)

        assert len(result.ranked_chunks) == 1
        rc = result.ranked_chunks[0]
        assert rc.is_compressed is False
        assert rc.compressed_content is None
        assert "compress" not in result.steps_applied
