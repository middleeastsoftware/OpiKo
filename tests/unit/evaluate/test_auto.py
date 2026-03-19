"""Tests for AutoEvaluator."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from opiko.evaluate.auto import AutoEvaluator
from opiko.evaluate.engine import EvalEngine
from opiko.shared.config import OpiKoSettings


@pytest.fixture
def settings():
    return OpiKoSettings(evaluate_auto=True)


@pytest.fixture
def mock_engine():
    return MagicMock(spec=EvalEngine)


@pytest.fixture
def evaluator(mock_engine, settings):
    return AutoEvaluator(
        engine=mock_engine,
        settings=settings,
        pg_session_factory=MagicMock(),
    )


@pytest.mark.asyncio
async def test_start_logs_warning_without_generation_logs(evaluator):
    await evaluator.start()
    assert not evaluator._running


@pytest.mark.asyncio
async def test_stop_is_idempotent(evaluator):
    await evaluator.stop()


def test_evaluate_auto_disabled():
    settings = OpiKoSettings(evaluate_auto=False)
    evaluator = AutoEvaluator(
        engine=MagicMock(spec=EvalEngine),
        settings=settings,
        pg_session_factory=MagicMock(),
    )
    assert not evaluator._running


@pytest.mark.asyncio
async def test_evaluate_latest_returns_empty(evaluator):
    results = await evaluator.evaluate_latest()
    assert results == []
