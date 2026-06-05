"""Tests for EvalEngine."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from opiko.evaluate.engine import EvalEngine
from opiko.evaluate.feedback import FeedbackAnalyzer
from opiko.evaluate.logger import EvalLogger
from opiko.evaluate.metrics.citation import CitationAccuracyMetric
from opiko.evaluate.metrics.ragas_adapter import RagasAdapter
from opiko.evaluate.models import (
    EvalChunk,
    EvalRequest,
    MetricScore,
)
from opiko.shared.config import OpiKoSettings


def _request(**overrides) -> EvalRequest:
    defaults = dict(
        query_text="What is X?",
        answer="X is Y.",
        context_chunks=[
            EvalChunk(chunk_id=uuid.uuid4(), content="X is Y", source="f.pdf"),
        ],
    )
    defaults.update(overrides)
    return EvalRequest(**defaults)


def _metric(name: str, score: float = 0.8) -> MetricScore:
    return MetricScore(name=name, score=score)


@pytest.fixture
def mock_ragas():
    adapter = MagicMock(spec=RagasAdapter)
    adapter.evaluate_all = AsyncMock(
        return_value=[
            _metric("faithfulness"),
            _metric("answer_relevancy"),
            _metric("context_precision"),
            _metric("context_recall"),
            _metric("hallucination", 0.1),
        ],
    )
    return adapter


@pytest.fixture
def mock_citation():
    metric = MagicMock(spec=CitationAccuracyMetric)
    metric.evaluate = AsyncMock(
        return_value=_metric("citation_accuracy", 0.9),
    )
    return metric


@pytest.fixture
def mock_feedback():
    analyzer = MagicMock(spec=FeedbackAnalyzer)
    analyzer.analyze.return_value = (None, None, False)
    return analyzer


@pytest.fixture
def mock_logger():
    lg = MagicMock(spec=EvalLogger)
    lg.log = AsyncMock()
    return lg


@pytest.fixture
def settings():
    return OpiKoSettings(
        evaluate_judge_model="gpt-4o",
        openai_api_key="test",
    )


@pytest.fixture
def engine(mock_ragas, mock_citation, mock_feedback, mock_logger, settings):
    return EvalEngine(
        ragas=mock_ragas,
        citation_metric=mock_citation,
        feedback_analyzer=mock_feedback,
        logger=mock_logger,
        settings=settings,
    )


@pytest.mark.asyncio
async def test_evaluate_happy_path(engine):
    result = await engine.evaluate(_request())
    assert result.faithfulness == 0.8
    assert result.answer_relevancy == 0.8
    assert result.hallucination == 0.1
    assert result.overall_score > 0


@pytest.mark.asyncio
async def test_citation_metric_invoked_without_explicit_citations(
    engine, mock_citation
):
    """Engine must delegate to the citation metric (which derives [N] markers
    from the answer) even when request.citations is None — not short-circuit."""
    result = await engine.evaluate(_request(citations=None))
    mock_citation.evaluate.assert_awaited_once()
    assert result.citation_accuracy == 0.9


@pytest.mark.asyncio
async def test_evaluate_logger_failure_ignored(engine, mock_logger):
    mock_logger.log = AsyncMock(side_effect=Exception("DB down"))
    result = await engine.evaluate(_request())
    assert result is not None
    assert result.faithfulness == 0.8


@pytest.mark.asyncio
async def test_evaluate_batch(engine):
    requests = [_request(), _request()]
    batch = await engine.evaluate_batch(requests)
    assert len(batch.results) == 2
    assert batch.summary.total == 2


@pytest.mark.asyncio
async def test_overall_score_inverts_hallucination(engine, mock_ragas):
    mock_ragas.evaluate_all = AsyncMock(
        return_value=[
            _metric("faithfulness", 1.0),
            _metric("answer_relevancy", 1.0),
            _metric("context_precision", 1.0),
            _metric("context_recall", 1.0),
            _metric("hallucination", 1.0),
        ],
    )
    result = await engine.evaluate(_request())
    # Hallucination 1.0 inverted to 0.0 in weighted avg → overall < 1.0
    assert result.overall_score < 1.0
