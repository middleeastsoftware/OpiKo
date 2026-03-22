"""Tests for MultiQueryTransformer."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from opiko.pre_retrieve.multi_query import MultiQueryTransformer


@pytest.fixture
def mock_client() -> AsyncMock:
    client = AsyncMock()
    client.complete_json = AsyncMock(
        return_value=[
            "What are best practices for RAG systems?",
            "How to improve retrieval accuracy in RAG?",
            "RAG architecture design patterns",
        ]
    )
    return client


@pytest.fixture
def transformer(mock_client: AsyncMock) -> MultiQueryTransformer:
    return MultiQueryTransformer(mock_client, max_queries=5)


async def test_multi_query_returns_multiple(
    transformer: MultiQueryTransformer,
) -> None:
    result = await transformer.transform("RAG best practices")
    assert len(result) == 3


async def test_multi_query_strategy_label(
    transformer: MultiQueryTransformer,
) -> None:
    result = await transformer.transform("RAG best practices")
    for q in result:
        assert q.strategy == "multi_query"


async def test_multi_query_preserves_original(
    transformer: MultiQueryTransformer,
) -> None:
    result = await transformer.transform("RAG best practices")
    for q in result:
        assert q.original_text == "RAG best practices"


async def test_multi_query_respects_max(mock_client: AsyncMock) -> None:
    mock_client.complete_json = AsyncMock(
        return_value=["q1", "q2", "q3", "q4", "q5", "q6", "q7"]
    )
    transformer = MultiQueryTransformer(mock_client, max_queries=3)
    result = await transformer.transform("test")
    assert len(result) == 3


async def test_multi_query_handles_dict_response(mock_client: AsyncMock) -> None:
    mock_client.complete_json = AsyncMock(
        return_value={"queries": ["q1", "q2"]}
    )
    transformer = MultiQueryTransformer(mock_client, max_queries=5)
    result = await transformer.transform("test")
    assert len(result) == 2
    assert result[0].transformed_text == "q1"
    assert result[1].transformed_text == "q2"


async def test_multi_query_calls_complete_json(
    transformer: MultiQueryTransformer, mock_client: AsyncMock
) -> None:
    await transformer.transform("how does RAG work?")
    mock_client.complete_json.assert_awaited_once()
    prompt = mock_client.complete_json.call_args[0][0]
    assert "how does RAG work?" in prompt


async def test_multi_query_empty_response(mock_client: AsyncMock) -> None:
    mock_client.complete_json = AsyncMock(return_value=[])
    transformer = MultiQueryTransformer(mock_client, max_queries=5)
    result = await transformer.transform("test")
    assert result == []
