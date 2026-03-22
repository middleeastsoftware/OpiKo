"""Tests for PreRetrievePipeline."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from opiko.pre_retrieve.models import TransformedQuery
from opiko.pre_retrieve.pipeline import PreRetrievePipeline


@pytest.fixture
def mock_transformer() -> AsyncMock:
    transformer = AsyncMock()
    transformer.transform = AsyncMock(
        return_value=[
            TransformedQuery(
                original_text="test",
                transformed_text="improved test",
                strategy="rewrite",
            )
        ]
    )
    return transformer


@pytest.fixture
def pipeline(mock_transformer: AsyncMock) -> PreRetrievePipeline:
    return PreRetrievePipeline(mock_transformer)


async def test_pipeline_returns_transform_result(pipeline: PreRetrievePipeline) -> None:
    result = await pipeline.run("test")
    assert result.original_query == "test"
    assert len(result.queries) == 1
    assert result.queries[0].transformed_text == "improved test"


async def test_pipeline_records_latency(pipeline: PreRetrievePipeline) -> None:
    result = await pipeline.run("test")
    assert result.latency_ms >= 0


async def test_pipeline_calls_transformer(
    pipeline: PreRetrievePipeline, mock_transformer: AsyncMock
) -> None:
    await pipeline.run("hello world")
    mock_transformer.transform.assert_awaited_once_with("hello world")


async def test_pipeline_with_empty_result(mock_transformer: AsyncMock) -> None:
    mock_transformer.transform = AsyncMock(return_value=[])
    pipeline = PreRetrievePipeline(mock_transformer)
    result = await pipeline.run("test")
    assert result.queries == []
    assert result.original_query == "test"


async def test_pipeline_with_multiple_queries(mock_transformer: AsyncMock) -> None:
    mock_transformer.transform = AsyncMock(
        return_value=[
            TransformedQuery(
                original_text="q",
                transformed_text="q1",
                strategy="multi_query",
            ),
            TransformedQuery(
                original_text="q",
                transformed_text="q2",
                strategy="multi_query",
            ),
        ]
    )
    pipeline = PreRetrievePipeline(mock_transformer)
    result = await pipeline.run("q")
    assert len(result.queries) == 2
