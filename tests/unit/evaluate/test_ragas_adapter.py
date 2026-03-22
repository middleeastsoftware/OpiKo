"""Tests for RAGAS adapter."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from opiko.evaluate.judge import JudgeLLM
from opiko.evaluate.metrics.ragas_adapter import RagasAdapter
from opiko.evaluate.models import MetricScore


@pytest.fixture
def mock_judge():
    judge = MagicMock(spec=JudgeLLM)
    judge.complete = AsyncMock(return_value="0.8")
    judge._client = MagicMock()
    judge._client._model = "gpt-4o"
    judge._client._api_key = "test-key"
    return judge


@pytest.fixture
def adapter(mock_judge):
    return RagasAdapter(mock_judge)


@pytest.mark.asyncio
async def test_evaluate_faithfulness_returns_metric_score(adapter):
    with patch.object(adapter, "_run_metric", new_callable=AsyncMock) as mock:
        mock.return_value = MetricScore(name="faithfulness", score=0.85)
        result = await adapter.evaluate_faithfulness("query", "answer", ["ctx"])
        assert result.name == "faithfulness"
        assert 0.0 <= result.score <= 1.0


@pytest.mark.asyncio
async def test_evaluate_all_returns_five_metrics(adapter):
    with patch.object(adapter, "_run_metric", new_callable=AsyncMock) as mock:
        mock.side_effect = [
            MetricScore(name=n, score=0.8)
            for n in [
                "faithfulness",
                "answer_relevancy",
                "context_precision",
                "context_recall",
                "hallucination",
            ]
        ]
        results = await adapter.evaluate_all("query", "answer", ["ctx"])
        assert len(results) == 5
        names = {r.name for r in results}
        expected = {
            "faithfulness",
            "answer_relevancy",
            "context_precision",
            "context_recall",
            "hallucination",
        }
        assert names == expected


@pytest.mark.asyncio
async def test_evaluate_all_clamps_out_of_range(adapter):
    with patch.object(adapter, "_run_metric", new_callable=AsyncMock) as mock:
        mock.side_effect = [
            MetricScore(name=n, score=1.5)
            for n in [
                "faithfulness",
                "answer_relevancy",
                "context_precision",
                "context_recall",
                "hallucination",
            ]
        ]
        results = await adapter.evaluate_all("query", "answer", ["ctx"])
        for r in results:
            assert r.score <= 1.0


@pytest.mark.asyncio
async def test_context_recall_without_ground_truth(adapter):
    result = await adapter.evaluate_context_recall(
        "query",
        "answer",
        ["ctx"],
        ground_truth=None,
    )
    assert result.score == 0.0
    assert "ground_truth" in (result.reason or "")
