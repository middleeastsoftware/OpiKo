"""Tests for HyDETransformer."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from opiko.pre_retrieve.hyde import HyDETransformer


@pytest.fixture
def mock_client() -> AsyncMock:
    client = AsyncMock()
    client.complete = AsyncMock(
        return_value=(
            "  Machine learning models can be optimized through "
            "hyperparameter tuning, which involves systematically "
            "searching for the best configuration.  "
        )
    )
    return client


@pytest.fixture
def hyde(mock_client: AsyncMock) -> HyDETransformer:
    return HyDETransformer(mock_client)


async def test_hyde_returns_single_query(hyde: HyDETransformer) -> None:
    result = await hyde.transform("How to optimize ML models?")
    assert len(result) == 1


async def test_hyde_strategy_label(hyde: HyDETransformer) -> None:
    result = await hyde.transform("How to optimize ML models?")
    assert result[0].strategy == "hyde"


async def test_hyde_preserves_original(hyde: HyDETransformer) -> None:
    result = await hyde.transform("How to optimize ML models?")
    assert result[0].original_text == "How to optimize ML models?"


async def test_hyde_strips_whitespace(hyde: HyDETransformer) -> None:
    result = await hyde.transform("How to optimize ML models?")
    assert not result[0].transformed_text.startswith(" ")
    assert not result[0].transformed_text.endswith(" ")


async def test_hyde_prompt_contains_question(
    hyde: HyDETransformer, mock_client: AsyncMock
) -> None:
    await hyde.transform("What is RAG?")
    mock_client.complete.assert_awaited_once()
    prompt = mock_client.complete.call_args[0][0]
    assert "What is RAG?" in prompt
    assert "passage" in prompt.lower()


async def test_hyde_transformed_text_is_passage(hyde: HyDETransformer) -> None:
    result = await hyde.transform("How to optimize ML models?")
    # The transformed text should be the hypothetical passage, not a question
    assert "hyperparameter tuning" in result[0].transformed_text
