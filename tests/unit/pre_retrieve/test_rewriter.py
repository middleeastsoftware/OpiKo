"""Tests for QueryRewriter."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from opiko.pre_retrieve.rewriter import QueryRewriter


@pytest.fixture
def mock_client() -> AsyncMock:
    client = AsyncMock()
    client.complete = AsyncMock(
        return_value="  What are the main findings of the study?  "
    )
    return client


@pytest.fixture
def rewriter(mock_client: AsyncMock) -> QueryRewriter:
    return QueryRewriter(mock_client)


async def test_rewrite_returns_single_query(rewriter: QueryRewriter) -> None:
    result = await rewriter.transform("findings of study")
    assert len(result) == 1


async def test_rewrite_strategy_label(rewriter: QueryRewriter) -> None:
    result = await rewriter.transform("findings of study")
    assert result[0].strategy == "rewrite"


async def test_rewrite_preserves_original(rewriter: QueryRewriter) -> None:
    result = await rewriter.transform("findings of study")
    assert result[0].original_text == "findings of study"


async def test_rewrite_strips_whitespace(rewriter: QueryRewriter) -> None:
    result = await rewriter.transform("findings of study")
    assert result[0].transformed_text == "What are the main findings of the study?"


async def test_rewrite_calls_llm(
    rewriter: QueryRewriter, mock_client: AsyncMock
) -> None:
    await rewriter.transform("test query")
    mock_client.complete.assert_awaited_once()
    prompt = mock_client.complete.call_args[0][0]
    assert "test query" in prompt


async def test_rewrite_empty_response(mock_client: AsyncMock) -> None:
    mock_client.complete = AsyncMock(return_value="   ")
    rewriter = QueryRewriter(mock_client)
    result = await rewriter.transform("some query")
    assert len(result) == 1
    assert result[0].transformed_text == ""
