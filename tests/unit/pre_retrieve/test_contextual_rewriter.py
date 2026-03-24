"""Tests for ContextualRewriter."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from opiko.pre_retrieve.contextual_rewriter import ContextualRewriter
from opiko.session.models import SessionTurn


def _make_turn(
    index: int = 0,
    query: str = "previous query",
    summary: str | None = "some results",
) -> SessionTurn:
    return SessionTurn(
        turn_index=index,
        query_text=query,
        rewritten_query=None,
        result_summary=summary,
        result_chunk_ids=None,
        created_at=datetime.now(UTC),
    )


@pytest.fixture
def mock_client() -> AsyncMock:
    client = AsyncMock()
    client.complete = AsyncMock(
        return_value="What are the key findings from the study?"
    )
    return client


async def test_passthrough_when_no_context(
    mock_client: AsyncMock,
) -> None:
    rewriter = ContextualRewriter(mock_client, [])
    result = await rewriter.transform("tell me more")

    assert len(result) == 1
    assert result[0].strategy == "contextual_passthrough"
    assert result[0].transformed_text == "tell me more"
    mock_client.complete.assert_not_awaited()


async def test_rewrites_with_context(
    mock_client: AsyncMock,
) -> None:
    turns = [_make_turn(0, "study findings")]
    rewriter = ContextualRewriter(mock_client, turns)
    result = await rewriter.transform("tell me more about that")

    assert len(result) == 1
    assert result[0].strategy == "contextual_rewrite"
    assert result[0].original_text == "tell me more about that"
    assert (
        result[0].transformed_text
        == "What are the key findings from the study?"
    )


async def test_prompt_includes_history(
    mock_client: AsyncMock,
) -> None:
    turns = [
        _make_turn(0, "first question", "answer one"),
        _make_turn(1, "second question", "answer two"),
    ]
    rewriter = ContextualRewriter(mock_client, turns)
    await rewriter.transform("follow up")

    mock_client.complete.assert_awaited_once()
    prompt = mock_client.complete.call_args[0][0]
    assert "first question" in prompt
    assert "second question" in prompt
    assert "answer one" in prompt
    assert "follow up" in prompt


async def test_metadata_includes_turns_used(
    mock_client: AsyncMock,
) -> None:
    turns = [_make_turn(0), _make_turn(1)]
    rewriter = ContextualRewriter(mock_client, turns)
    result = await rewriter.transform("query")

    assert result[0].metadata["context_turns_used"] == 2


async def test_empty_llm_response_falls_back(
    mock_client: AsyncMock,
) -> None:
    mock_client.complete = AsyncMock(return_value="   ")
    turns = [_make_turn()]
    rewriter = ContextualRewriter(mock_client, turns)
    result = await rewriter.transform("original query")

    # Falls back to original when LLM returns empty
    assert result[0].transformed_text == "original query"
