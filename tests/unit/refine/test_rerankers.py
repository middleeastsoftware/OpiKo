"""Unit tests for refine rerankers (all external APIs mocked)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.unit.refine.conftest import make_enriched_result


class TestCohereReranker:
    @pytest.mark.asyncio
    async def test_scores_mapped_correctly(self) -> None:
        from opiko.refine.rerankers.cohere import CohereReranker

        chunks = [
            make_enriched_result(content="doc A"),
            make_enriched_result(content="doc B"),
        ]

        mock_result_0 = MagicMock(index=0, relevance_score=0.9)
        mock_result_1 = MagicMock(index=1, relevance_score=0.3)
        mock_response = MagicMock(results=[mock_result_0, mock_result_1])

        with patch("opiko.refine.rerankers.cohere.cohere") as mock_mod:
            mock_client = AsyncMock()
            mock_mod.AsyncClientV2.return_value = mock_client
            mock_client.rerank = AsyncMock(return_value=mock_response)

            reranker = CohereReranker(api_key="test-key")
            result = await reranker.rerank("test query", chunks)

        assert len(result) == 2
        assert result[0][1] == 0.9
        assert result[1][1] == 0.3
        assert result[0][0].content == "doc A"

    @pytest.mark.asyncio
    async def test_retry_on_rate_limit(self) -> None:
        from opiko.refine.rerankers.cohere import CohereReranker

        chunks = [make_enriched_result(content="doc A")]
        mock_result = MagicMock(index=0, relevance_score=0.8)
        mock_response = MagicMock(results=[mock_result])

        with patch("opiko.refine.rerankers.cohere.cohere") as mock_mod:
            mock_client = AsyncMock()
            mock_mod.AsyncClientV2.return_value = mock_client
            mock_client.rerank = AsyncMock(
                side_effect=[Exception("rate limit"), mock_response]
            )

            reranker = CohereReranker(api_key="test-key")
            result = await reranker.rerank("test query", chunks)

        assert len(result) == 1
        assert result[0][1] == 0.8
        assert mock_client.rerank.await_count == 2


class TestLLMReranker:
    @staticmethod
    def _mock_litellm_response(content: str) -> MagicMock:
        choice = MagicMock()
        choice.message.content = content
        resp = MagicMock()
        resp.choices = [choice]
        return resp

    @pytest.mark.asyncio
    async def test_valid_float_parsed(self) -> None:
        from opiko.refine.rerankers.llm import LLMReranker

        chunks = [make_enriched_result(content="doc A")]

        with patch("litellm.acompletion", new_callable=AsyncMock) as mock:
            mock.return_value = self._mock_litellm_response("0.85")
            reranker = LLMReranker(
                provider="openai",
                api_key="test-key",
                batch_size=5,
            )
            result = await reranker.rerank("test query", chunks)

        assert len(result) == 1
        assert result[0][1] == 0.85

    @pytest.mark.asyncio
    async def test_unparseable_response_returns_zero(self) -> None:
        from opiko.refine.rerankers.llm import LLMReranker

        chunks = [make_enriched_result(content="doc A")]

        with patch("litellm.acompletion", new_callable=AsyncMock) as mock:
            mock.return_value = self._mock_litellm_response("not a number")
            reranker = LLMReranker(
                provider="openai",
                api_key="test-key",
                batch_size=5,
            )
            result = await reranker.rerank("test query", chunks)

        assert len(result) == 1
        assert result[0][1] == 0.0

    @pytest.mark.asyncio
    async def test_batching_controls_concurrency(self) -> None:
        """batch_size=2, 5 chunks -> 5 total API calls, processed in batches of 2."""
        from opiko.refine.rerankers.llm import LLMReranker

        chunks = [make_enriched_result(content=f"doc {i}") for i in range(5)]

        with patch("litellm.acompletion", new_callable=AsyncMock) as mock:
            mock.return_value = self._mock_litellm_response("0.5")
            reranker = LLMReranker(
                provider="openai",
                api_key="test-key",
                batch_size=2,
            )
            result = await reranker.rerank("test query", chunks)

        assert len(result) == 5
        assert mock.await_count == 5

    @pytest.mark.asyncio
    async def test_api_base_passed_to_client(self) -> None:
        from opiko.refine.rerankers.llm import LLMReranker

        reranker = LLMReranker(
            provider="openai",
            api_key="test-key",
            api_base="https://proxy.example.com/v1",
        )
        assert reranker._client._api_base == "https://proxy.example.com/v1"


class TestGetReranker:
    @pytest.mark.asyncio
    async def test_cohere_provider(self) -> None:
        from opiko.refine.rerankers.cohere import CohereReranker
        from opiko.refine.rerankers.factory import get_reranker
        from opiko.shared.config import OpiKoSettings

        with patch("opiko.refine.rerankers.cohere.cohere"):
            settings = OpiKoSettings(cohere_api_key="test")
            reranker = await get_reranker("cohere", settings)

        assert isinstance(reranker, CohereReranker)

    @pytest.mark.asyncio
    async def test_unknown_provider_raises(self) -> None:
        from opiko.refine.rerankers.factory import get_reranker
        from opiko.shared.config import OpiKoSettings

        settings = OpiKoSettings()

        with pytest.raises(ValueError, match="Unsupported reranker provider"):
            await get_reranker("unknown", settings)
