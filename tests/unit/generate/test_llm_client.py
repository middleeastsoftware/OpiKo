"""Tests for LLM abstraction layer."""

from __future__ import annotations

import abc
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from opiko.generate.llm.base import BaseLLMClient
from opiko.generate.llm.factory import get_llm_client
from opiko.generate.llm.litellm_client import LiteLLMClient
from opiko.shared.config import OpiKoSettings

# --- BaseLLMClient tests ---


def test_base_llm_client_is_abstract():
    assert issubclass(BaseLLMClient, abc.ABC)
    with pytest.raises(TypeError):
        BaseLLMClient()  # type: ignore[abstract]


def test_base_llm_client_has_required_methods():
    methods = {"complete", "complete_json", "complete_messages"}
    for method in methods:
        assert hasattr(BaseLLMClient, method)


# --- LiteLLMClient tests ---


@pytest.fixture
def client():
    return LiteLLMClient(
        model="gpt-4o-mini",
        temperature=0.7,
        max_tokens=100,
        api_key="test-key",
    )


def _mock_response(content: str):
    """Create a mock litellm response."""
    choice = MagicMock()
    choice.message.content = content
    resp = MagicMock()
    resp.choices = [choice]
    return resp


@pytest.mark.asyncio
async def test_complete_returns_string(client):
    with patch("litellm.acompletion", new_callable=AsyncMock) as mock:
        mock.return_value = _mock_response("Hello world")
        result = await client.complete("Say hello")
        assert result == "Hello world"
        mock.assert_called_once()


@pytest.mark.asyncio
async def test_complete_forwards_timeout_to_litellm():
    """A configured timeout must bound the underlying LLM call."""
    timed_client = LiteLLMClient(model="gpt-4o-mini", api_key="k", timeout=12.5)
    with patch("litellm.acompletion", new_callable=AsyncMock) as mock:
        mock.return_value = _mock_response("hi")
        await timed_client.complete("x")
        assert mock.call_args.kwargs.get("timeout") == 12.5


@pytest.mark.asyncio
async def test_complete_omits_timeout_when_unset(client):
    """No timeout configured -> don't send one (litellm keeps its default)."""
    with patch("litellm.acompletion", new_callable=AsyncMock) as mock:
        mock.return_value = _mock_response("hi")
        await client.complete("x")
        assert "timeout" not in mock.call_args.kwargs


@pytest.mark.asyncio
async def test_complete_hard_caps_slow_call():
    """A call slower than the timeout is cut off (wall-clock), not amplified."""
    timed_client = LiteLLMClient(model="gpt-4o-mini", api_key="k", timeout=0.05)

    async def _slow(**_kw):
        await asyncio.sleep(2.0)
        return _mock_response("late")

    with patch("litellm.acompletion", new=_slow), pytest.raises(TimeoutError):
        await timed_client.complete("x")


@pytest.mark.asyncio
async def test_complete_json_parses_valid_json(client):
    with patch("litellm.acompletion", new_callable=AsyncMock) as mock:
        mock.return_value = _mock_response('{"key": "value"}')
        result = await client.complete_json("Return JSON")
        assert result == {"key": "value"}


@pytest.mark.asyncio
async def test_complete_json_strips_markdown_fences(client):
    with patch("litellm.acompletion", new_callable=AsyncMock) as mock:
        mock.return_value = _mock_response('```json\n{"key": "value"}\n```')
        result = await client.complete_json("Return JSON")
        assert result == {"key": "value"}


@pytest.mark.asyncio
async def test_complete_json_raises_on_unparseable(client):
    with patch("litellm.acompletion", new_callable=AsyncMock) as mock:
        mock.return_value = _mock_response("not json at all")
        with pytest.raises(ValueError, match="not json at all"):
            await client.complete_json("Return JSON")


@pytest.mark.asyncio
async def test_complete_messages_passes_messages(client):
    with patch("litellm.acompletion", new_callable=AsyncMock) as mock:
        mock.return_value = _mock_response("response")
        messages = [{"role": "user", "content": "hello"}]
        result = await client.complete_messages(messages)
        assert result == "response"
        call_kwargs = mock.call_args
        assert call_kwargs.kwargs["messages"] == messages


def test_temperature_clamped():
    c = LiteLLMClient(model="gpt-4o", temperature=5.0)
    assert c._temperature == 2.0

    c2 = LiteLLMClient(model="gpt-4o", temperature=-1.0)
    assert c2._temperature == 0.0


def test_infer_provider():
    c = LiteLLMClient(model="gpt-4o")
    assert c._infer_provider() == "openai"

    c2 = LiteLLMClient(model="anthropic/claude-3")
    assert c2._infer_provider() == "anthropic"

    c3 = LiteLLMClient(model="ollama/llama3")
    assert c3._infer_provider() == "ollama"


# --- Factory tests (now async) ---


def _settings(**overrides) -> OpiKoSettings:
    defaults = {
        "openai_api_key": "sk-test",
        "anthropic_api_key": "ant-test",
        "cohere_api_key": "co-test",
        "azure_openai_api_key": "az-test",
        "azure_openai_api_base": "https://myazure.openai.azure.com",
        "ollama_api_base": "http://localhost:11434",
    }
    defaults.update(overrides)
    return OpiKoSettings(**defaults)


@pytest.mark.asyncio
async def test_factory_openai_model():
    client = await get_llm_client("gpt-4o", _settings())
    assert isinstance(client, LiteLLMClient)
    assert client._api_key == "sk-test"


@pytest.mark.asyncio
async def test_factory_anthropic_model():
    client = await get_llm_client("anthropic/claude-3-5-sonnet-20241022", _settings())
    assert isinstance(client, LiteLLMClient)
    assert client._api_key == "ant-test"


@pytest.mark.asyncio
async def test_factory_azure_model():
    client = await get_llm_client("azure/my-deployment", _settings())
    assert isinstance(client, LiteLLMClient)
    assert client._api_key == "az-test"
    assert client._api_base == "https://myazure.openai.azure.com"


@pytest.mark.asyncio
async def test_factory_cohere_model():
    client = await get_llm_client("cohere/command-r-plus", _settings())
    assert isinstance(client, LiteLLMClient)
    assert client._api_key == "co-test"


@pytest.mark.asyncio
async def test_factory_ollama_model():
    client = await get_llm_client("ollama/llama3", _settings())
    assert isinstance(client, LiteLLMClient)
    assert client._api_key is None
    assert client._api_base == "http://localhost:11434"


@pytest.mark.asyncio
async def test_factory_unknown_provider():
    with pytest.raises(ValueError, match="Unsupported provider"):
        await get_llm_client("unknown_provider/model", _settings())


@pytest.mark.asyncio
async def test_factory_with_resolver():
    from opiko.ingest.repositories.pg_credential import CredentialRecord
    from opiko.shared.credentials import CredentialResolver

    settings = _settings(openai_api_key=None)
    repo = AsyncMock()
    repo.get_credential = AsyncMock(
        return_value=CredentialRecord(
            api_key="sk-from-db",
            base_url="https://proxy.example.com/v1",
        ),
    )
    resolver = CredentialResolver(settings, credential_repo=repo)
    client = await get_llm_client("gpt-4o", settings, resolver=resolver)
    assert isinstance(client, LiteLLMClient)
    assert client._api_key == "sk-from-db"
    assert client._api_base == "https://proxy.example.com/v1"


@pytest.mark.asyncio
async def test_factory_without_resolver_uses_settings():
    client = await get_llm_client("gpt-4o", _settings())
    assert client._api_key == "sk-test"
    assert client._api_base is None
