"""Tests for ProviderValidator."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from opiko.api.validators import ProviderValidator
from opiko.shared.config import OpiKoSettings
from opiko.shared.credentials import CredentialResolver


def _make_settings(**overrides) -> OpiKoSettings:
    defaults = {"pg_password": "test", "openai_api_key": "sk-test"}
    defaults.update(overrides)
    return OpiKoSettings(**defaults)


def _make_resolver(**overrides) -> CredentialResolver:
    return CredentialResolver(_make_settings(**overrides))


@pytest.fixture
def validator() -> ProviderValidator:
    return ProviderValidator()


class TestOpenAI:
    @pytest.mark.asyncio
    async def test_openai_valid(self, validator) -> None:
        mock_client = AsyncMock()
        mock_client.embeddings.create = AsyncMock(return_value=MagicMock())
        with patch("openai.AsyncOpenAI", return_value=mock_client):
            result = await validator.validate(
                "openai",
                "sk-key",
                _make_resolver(),
            )
        assert result.success is True
        assert result.provider == "openai"
        assert result.latency_ms > 0

    @pytest.mark.asyncio
    async def test_openai_invalid_key(self, validator) -> None:
        mock_client = AsyncMock()
        mock_client.embeddings.create = AsyncMock(
            side_effect=Exception("Incorrect API key provided")
        )
        with patch("openai.AsyncOpenAI", return_value=mock_client):
            result = await validator.validate(
                "openai",
                "sk-bad",
                _make_resolver(),
            )
        assert result.success is False
        assert "Incorrect API key" in result.error


class TestCohere:
    @pytest.mark.asyncio
    async def test_cohere_valid(self, validator) -> None:
        mock_client = AsyncMock()
        mock_client.embed = AsyncMock(return_value=MagicMock())
        with patch("cohere.AsyncClientV2", return_value=mock_client):
            result = await validator.validate(
                "cohere",
                "co-key",
                _make_resolver(cohere_api_key="co-key"),
            )
        assert result.success is True
        assert result.provider == "cohere"


class TestLocal:
    @pytest.mark.asyncio
    async def test_local_valid(self, validator) -> None:
        mock_st_class = MagicMock()
        mock_st_instance = MagicMock()
        mock_st_instance.encode = MagicMock(return_value=[[0.1, 0.2]])
        mock_st_class.return_value = mock_st_instance
        mock_module = MagicMock()
        mock_module.SentenceTransformer = mock_st_class
        with patch.dict("sys.modules", {"sentence_transformers": mock_module}):
            result = await validator.validate(
                "local",
                None,
                _make_resolver(),
            )
        assert result.success is True
        assert result.provider == "local"

    @pytest.mark.asyncio
    async def test_local_import_error(self, validator) -> None:
        with patch.dict("sys.modules", {"sentence_transformers": None}):
            result = await validator.validate(
                "local",
                None,
                _make_resolver(),
            )
        assert result.success is False
        assert result.error is not None


class TestAnthropic:
    @pytest.mark.asyncio
    async def test_anthropic_valid(self, validator) -> None:
        mock_client = AsyncMock()
        mock_client.messages.create = AsyncMock(return_value=MagicMock())
        with patch("anthropic.AsyncAnthropic", return_value=mock_client):
            result = await validator.validate(
                "anthropic",
                "sk-ant-key",
                _make_resolver(anthropic_api_key="sk-ant-key"),
            )
        assert result.success is True
        assert result.provider == "anthropic"


class TestUnsupported:
    @pytest.mark.asyncio
    async def test_unsupported_provider(self, validator) -> None:
        result = await validator.validate(
            "unknown",
            None,
            _make_resolver(),
        )
        assert result.success is False
        assert "Unsupported" in result.error
