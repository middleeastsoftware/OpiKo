"""Tests for feedback analyzer."""

from __future__ import annotations

import pytest

from opiko.evaluate.feedback import FeedbackAnalyzer
from opiko.evaluate.models import EvalResult
from opiko.shared.config import OpiKoSettings


def _result(**overrides) -> EvalResult:
    defaults = dict(
        query_text="q",
        faithfulness=0.9,
        answer_relevancy=0.9,
        context_precision=0.9,
        context_recall=0.9,
        hallucination=0.1,
        citation_accuracy=0.9,
        overall_score=0.9,
        metrics=[],
        feedback_target=None,
        feedback_reason=None,
        needs_retry=False,
        judge_model="gpt-4o",
        latency_ms=100.0,
    )
    defaults.update(overrides)
    return EvalResult(**defaults)


@pytest.fixture
def settings():
    return OpiKoSettings()


@pytest.fixture
def analyzer(settings):
    return FeedbackAnalyzer(settings)


def test_all_passing(analyzer):
    target, reason, retry = analyzer.analyze(_result())
    assert target is None
    assert reason is None
    assert retry is False


def test_low_context_precision(analyzer):
    target, reason, _retry = analyzer.analyze(_result(context_precision=0.3))
    assert target == "retrieve"
    assert "context_precision" in (reason or "").lower()


def test_low_context_recall(analyzer):
    target, _reason, _retry = analyzer.analyze(_result(context_recall=0.3))
    assert target == "retrieve"


def test_low_faithfulness(analyzer):
    target, _reason, _retry = analyzer.analyze(_result(faithfulness=0.3))
    assert target == "refine"


def test_high_hallucination(analyzer):
    target, _reason, _retry = analyzer.analyze(_result(hallucination=0.8))
    assert target == "refine"


def test_low_answer_relevancy(analyzer):
    target, _reason, _retry = analyzer.analyze(_result(answer_relevancy=0.3))
    assert target == "generate"


def test_low_citation_accuracy(analyzer):
    target, _reason, _retry = analyzer.analyze(_result(citation_accuracy=0.3))
    assert target == "generate"


def test_worst_deviation_wins(analyzer):
    target, _reason, _retry = analyzer.analyze(
        _result(context_precision=0.1, answer_relevancy=0.5),
    )
    assert target == "retrieve"


def test_needs_retry_with_auto_retry():
    settings_with_retry = OpiKoSettings(evaluate_auto_retry=True)
    analyzer = FeedbackAnalyzer(settings_with_retry)
    _target, _reason, retry = analyzer.analyze(_result(faithfulness=0.3))
    assert retry is True


def test_no_retry_without_auto_retry(analyzer):
    _target, _reason, retry = analyzer.analyze(_result(faithfulness=0.3))
    assert retry is False


def test_reason_lists_all_failing(analyzer):
    _target, reason, _retry = analyzer.analyze(
        _result(faithfulness=0.3, context_recall=0.2),
    )
    assert "faithfulness" in (reason or "").lower()
    assert "context_recall" in (reason or "").lower()
