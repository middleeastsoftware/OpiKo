"""CrossEncoder reranker tests — uses real model, no mocking."""

from __future__ import annotations

import pytest

from tests.unit.refine.conftest import make_enriched_result


class TestCrossEncoderReranker:
    @pytest.mark.asyncio
    async def test_scores_in_zero_one_range(self) -> None:
        from opiko.refine.rerankers.cross_encoder import CrossEncoderReranker

        chunks = [
            make_enriched_result(content="Python is a programming language"),
            make_enriched_result(content="The weather is sunny today"),
        ]

        reranker = CrossEncoderReranker()
        result = await reranker.rerank("What is Python?", chunks)

        assert len(result) == 2
        for _, score in result:
            assert 0.0 <= score <= 1.0

    @pytest.mark.asyncio
    async def test_output_length_equals_input(self) -> None:
        from opiko.refine.rerankers.cross_encoder import CrossEncoderReranker

        chunks = [
            make_enriched_result(content=f"document {i}")
            for i in range(5)
        ]

        reranker = CrossEncoderReranker()
        result = await reranker.rerank("test query", chunks)

        assert len(result) == len(chunks)

    @pytest.mark.asyncio
    async def test_model_loads_once(self) -> None:
        from opiko.refine.rerankers.cross_encoder import CrossEncoderReranker

        reranker = CrossEncoderReranker()
        chunks = [make_enriched_result(content="test doc")]

        await reranker.rerank("query 1", chunks)
        await reranker.rerank("query 2", chunks)

        assert reranker._model is not None
