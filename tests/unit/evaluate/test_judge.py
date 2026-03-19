"""Tests for JudgeLLM."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from opiko.evaluate.judge import JudgeLLM
from opiko.generate.llm.litellm_client import LiteLLMClient


@pytest.fixture
def mock_client():
    return LiteLLMClient(
        model="gpt-4o",
        temperature=0.0,
        max_tokens=1024,
        api_key="test-key",
    )


@pytest.fixture
def judge(mock_client):
    return JudgeLLM(mock_client)


@pytest.mark.asyncio
async def test_complete_delegates_to_client(judge):
    judge._client.complete = AsyncMock(return_value="result")
    result = await judge.complete("prompt")
    assert result == "result"
    judge._client.complete.assert_called_once_with("prompt")


@pytest.mark.asyncio
async def test_complete_json_delegates_to_client(judge):
    judge._client.complete_json = AsyncMock(return_value={"key": "value"})
    result = await judge.complete_json("prompt")
    assert result == {"key": "value"}


def test_judge_stores_client(mock_client):
    judge = JudgeLLM(mock_client)
    assert judge._client is mock_client
