"""Tests for the LLM-based query router."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from opiko.route.llm_router import LLMRouter


@pytest.fixture
def mock_client() -> AsyncMock:
    client = AsyncMock()
    client.complete_json = AsyncMock(
        return_value={
            "strategy": "vector",
            "confidence": 0.9,
            "reasoning": "semantic query",
        }
    )
    return client


@pytest.fixture
def router(mock_client: AsyncMock) -> LLMRouter:
    return LLMRouter(mock_client)


async def test_llm_router_parses_json(
    router: LLMRouter, mock_client: AsyncMock
) -> None:
    decision = await router.route("What are the key findings?")

    assert decision.strategy == "vector"
    assert decision.confidence == 0.9
    assert decision.reasoning == "semantic query"
    mock_client.complete_json.assert_awaited_once()


async def test_llm_router_defaults_on_missing_keys(
    mock_client: AsyncMock,
) -> None:
    mock_client.complete_json.return_value = {}
    router = LLMRouter(mock_client)

    decision = await router.route("some query")

    assert decision.strategy == "vector"
    assert decision.confidence == 0.5
    assert decision.reasoning == ""


async def test_llm_router_keyword_strategy(mock_client: AsyncMock) -> None:
    mock_client.complete_json.return_value = {
        "strategy": "keyword",
        "confidence": 0.85,
        "reasoning": "exact match needed",
    }
    router = LLMRouter(mock_client)

    decision = await router.route('find "specific term"')

    assert decision.strategy == "keyword"
    assert decision.confidence == 0.85


async def test_llm_router_hybrid_strategy(mock_client: AsyncMock) -> None:
    mock_client.complete_json.return_value = {
        "strategy": "hybrid",
        "confidence": 0.6,
        "reasoning": "mixed intent",
    }
    router = LLMRouter(mock_client)

    decision = await router.route("machine learning applications")

    assert decision.strategy == "hybrid"
    assert decision.confidence == 0.6


async def test_llm_router_passes_query_in_prompt(
    router: LLMRouter, mock_client: AsyncMock
) -> None:
    await router.route("my test query")

    call_args = mock_client.complete_json.call_args
    prompt = call_args[0][0]
    assert "my test query" in prompt


async def test_llm_router_confidence_coerced_to_float(
    mock_client: AsyncMock,
) -> None:
    mock_client.complete_json.return_value = {
        "strategy": "vector",
        "confidence": "0.75",
        "reasoning": "test",
    }
    router = LLMRouter(mock_client)

    decision = await router.route("test")

    assert decision.confidence == 0.75
    assert isinstance(decision.confidence, float)
