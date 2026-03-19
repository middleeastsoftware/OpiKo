"""Tests for evaluate domain models."""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from opiko.evaluate.models import (
    BatchEvalRequest,
    BatchEvalResult,
    EvalChunk,
    EvalCitation,
    EvalRequest,
    EvalResult,
    EvalSummary,
    MetricScore,
)


def test_metric_score_clamps_above_one():
    ms = MetricScore(name="test", score=1.5, reason=None)
    assert ms.score == 1.0


def test_metric_score_clamps_below_zero():
    ms = MetricScore(name="test", score=-0.3, reason=None)
    assert ms.score == 0.0


def test_metric_score_valid_range():
    ms = MetricScore(name="test", score=0.75, reason="good")
    assert ms.score == 0.75
    assert ms.reason == "good"


def test_eval_chunk_frozen():
    chunk = EvalChunk(
        chunk_id=uuid.uuid4(),
        content="text",
        source="/file.pdf",
        page_number=1,
    )
    with pytest.raises(ValidationError):
        chunk.content = "modified"


def test_eval_request_minimal():
    req = EvalRequest(
        query_text="What is X?",
        answer="X is Y.",
        context_chunks=[],
    )
    assert req.citations is None
    assert req.search_log_id is None
    assert req.ground_truth is None


def test_eval_result_has_auto_id():
    result = EvalResult(
        query_text="q",
        faithfulness=0.8,
        answer_relevancy=0.7,
        context_precision=0.6,
        context_recall=0.5,
        hallucination=0.1,
        citation_accuracy=0.9,
        overall_score=0.7,
        metrics=[],
        feedback_target=None,
        feedback_reason=None,
        needs_retry=False,
        judge_model="gpt-4o",
        latency_ms=100.0,
    )
    assert result.id is not None
    assert isinstance(result.id, uuid.UUID)
    assert result.created_at is not None


def test_eval_result_clamps_scores():
    result = EvalResult(
        query_text="q",
        faithfulness=1.5,
        answer_relevancy=-0.1,
        context_precision=0.6,
        context_recall=0.5,
        hallucination=0.1,
        citation_accuracy=0.9,
        overall_score=2.0,
        metrics=[],
        feedback_target=None,
        feedback_reason=None,
        needs_retry=False,
        judge_model="gpt-4o",
        latency_ms=100.0,
    )
    assert result.faithfulness == 1.0
    assert result.answer_relevancy == 0.0
    assert result.overall_score == 1.0


def test_eval_summary_fields():
    summary = EvalSummary(
        total=10,
        avg_faithfulness=0.8,
        avg_answer_relevancy=0.7,
        avg_context_precision=0.6,
        avg_context_recall=0.5,
        avg_hallucination=0.1,
        avg_citation_accuracy=0.9,
        avg_overall_score=0.7,
        below_threshold_count=2,
    )
    assert summary.total == 10


def test_eval_log_model_importable():
    from opiko.evaluate.db.pg_models import EvalLogModel
    assert EvalLogModel.__tablename__ == "eval_logs"
