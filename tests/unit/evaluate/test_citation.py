"""Tests for citation accuracy metric."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from opiko.evaluate.judge import JudgeLLM
from opiko.evaluate.metrics.citation import CitationAccuracyMetric
from opiko.evaluate.models import EvalChunk, EvalCitation


def _chunk(content: str = "test content") -> EvalChunk:
    return EvalChunk(chunk_id=uuid.uuid4(), content=content, source="f.pdf")


def _citation(index: int, chunk_id: uuid.UUID) -> EvalCitation:
    return EvalCitation(index=index, chunk_id=chunk_id, source="f.pdf", quote="q")


@pytest.fixture
def mock_judge():
    judge = MagicMock(spec=JudgeLLM)
    judge.complete = AsyncMock(return_value="yes")
    return judge


@pytest.fixture
def metric(mock_judge):
    return CitationAccuracyMetric(mock_judge, max_concurrency=5)


@pytest.mark.asyncio
async def test_all_verified(metric):
    chunks = [_chunk("The earth is round")]
    citations = [_citation(0, chunks[0].chunk_id)]
    answer = "The earth is round [1]."
    result = await metric.evaluate(answer, citations, chunks)
    assert result.score == 1.0


@pytest.mark.asyncio
async def test_none_verified(metric):
    metric._judge.complete = AsyncMock(return_value="no")
    chunks = [_chunk()]
    citations = [_citation(0, chunks[0].chunk_id)]
    answer = "Something [1]."
    result = await metric.evaluate(answer, citations, chunks)
    assert result.score == 0.0


@pytest.mark.asyncio
async def test_partial_verified(metric):
    side_effects = ["yes", "no"]
    metric._judge.complete = AsyncMock(side_effect=side_effects)
    chunks = [_chunk("chunk0"), _chunk("chunk1")]
    citations = [
        _citation(0, chunks[0].chunk_id),
        _citation(1, chunks[1].chunk_id),
    ]
    answer = "Fact one [1]. Fact two [2]."
    result = await metric.evaluate(answer, citations, chunks)
    assert result.score == 0.5


@pytest.mark.asyncio
async def test_no_markers(metric):
    chunks = [_chunk()]
    citations = [_citation(0, chunks[0].chunk_id)]
    answer = "No citations here."
    result = await metric.evaluate(answer, citations, chunks)
    assert result.score == 0.0
    assert "No citations found" in (result.reason or "")


@pytest.mark.asyncio
async def test_index_out_of_range(metric):
    chunks = [_chunk()]
    citations = [_citation(5, uuid.uuid4())]
    answer = "Something [6]."
    result = await metric.evaluate(answer, citations, chunks)
    assert result.score == 0.0


@pytest.mark.asyncio
async def test_derives_citations_from_markers_when_none(metric):
    """When no explicit citations are passed, derive them from [N] markers."""
    chunks = [_chunk("The earth is round")]
    answer = "The earth is round [1]."
    result = await metric.evaluate(answer, None, chunks)
    assert result.score == 1.0
    assert "1/1" in (result.reason or "")


@pytest.mark.asyncio
async def test_derives_citations_from_markers_when_empty(metric):
    """Empty citations list also falls back to marker derivation."""
    metric._judge.complete = AsyncMock(side_effect=["yes", "no"])
    chunks = [_chunk("chunk0"), _chunk("chunk1")]
    answer = "Fact one [1]. Fact two [2]."
    result = await metric.evaluate(answer, [], chunks)
    assert result.score == 0.5


@pytest.mark.asyncio
async def test_derived_marker_out_of_range_not_verified(metric):
    """A [2] marker with only one context chunk cannot be verified."""
    chunks = [_chunk("only chunk")]
    answer = "Real fact [1]. Hallucinated [2]."
    result = await metric.evaluate(answer, None, chunks)
    assert result.score == 0.5  # [1] verified, [2] has no chunk
