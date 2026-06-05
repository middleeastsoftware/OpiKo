"""Tests for CredentialResolver."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from opiko.ingest.repositories.pg_credential import CredentialRecord
from opiko.shared.config import OpiKoSettings
from opiko.shared.credentials import (
    PROVIDER_BASE_URL_REGISTRY,
    PROVIDER_ENV_REGISTRY,
    CredentialResolver,
    ResolvedCredential,
)
from opiko.shared.exceptions import CredentialError


def _make_settings(**kwargs: object) -> OpiKoSettings:
    defaults = {"pg_password": "test"}
    defaults.update(kwargs)
    return OpiKoSettings(**defaults)  # type: ignore[arg-type]


def _mock_repo(
    get_value_return: str | None = None,
    get_credential_return: CredentialRecord | None = None,
) -> AsyncMock:
    repo = AsyncMock()
    repo.get_value = AsyncMock(return_value=get_value_return)
    # If get_credential_return not explicitly provided, derive from get_value_return
    if get_credential_return is None and get_value_return is not None:
        get_credential_return = CredentialRecord(api_key=get_value_return)
    repo.get_credential = AsyncMock(return_value=get_credential_return)
    return repo


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


class TestProviderEnvRegistry:
    def test_contains_all_providers(self) -> None:
        assert set(PROVIDER_ENV_REGISTRY) == {
            "openai",
            "cohere",
            "anthropic",
            "azure",
            "ollama",
            "local",
        }

    def test_local_has_no_env_field(self) -> None:
        assert PROVIDER_ENV_REGISTRY["local"] is None


# ---------------------------------------------------------------------------
# Env-only resolution (no repo)
# ---------------------------------------------------------------------------


class TestEnvOnly:
    @pytest.mark.asyncio
    async def test_resolve_from_env(self) -> None:
        settings = _make_settings(openai_api_key="sk-env")
        resolver = CredentialResolver(settings)
        assert await resolver.resolve("openai") == "sk-env"

    @pytest.mark.asyncio
    async def test_missing_credential_raises(self) -> None:
        settings = _make_settings(openai_api_key=None)
        resolver = CredentialResolver(settings)
        with pytest.raises(CredentialError, match="API key required"):
            await resolver.resolve("openai")

    @pytest.mark.asyncio
    async def test_resolve_optional_returns_none(self) -> None:
        settings = _make_settings(openai_api_key=None)
        resolver = CredentialResolver(settings)
        assert await resolver.resolve_optional("openai") is None


# ---------------------------------------------------------------------------
# DB-first resolution
# ---------------------------------------------------------------------------


class TestDBFirst:
    @pytest.mark.asyncio
    async def test_db_takes_priority_over_env(self) -> None:
        settings = _make_settings(openai_api_key="sk-env")
        repo = _mock_repo("sk-db")
        resolver = CredentialResolver(settings, credential_repo=repo)
        assert await resolver.resolve("openai") == "sk-db"

    @pytest.mark.asyncio
    async def test_env_fallback_when_db_empty(self) -> None:
        settings = _make_settings(openai_api_key="sk-env")
        repo = _mock_repo(None)
        resolver = CredentialResolver(settings, credential_repo=repo)
        assert await resolver.resolve("openai") == "sk-env"

    @pytest.mark.asyncio
    async def test_db_error_falls_back_to_env(self) -> None:
        settings = _make_settings(openai_api_key="sk-env")
        repo = AsyncMock()
        repo.get_credential = AsyncMock(side_effect=RuntimeError("DB down"))
        resolver = CredentialResolver(settings, credential_repo=repo)
        assert await resolver.resolve("openai") == "sk-env"

    @pytest.mark.asyncio
    async def test_both_missing_raises(self) -> None:
        settings = _make_settings(openai_api_key=None)
        repo = _mock_repo(None)
        resolver = CredentialResolver(settings, credential_repo=repo)
        with pytest.raises(CredentialError):
            await resolver.resolve("openai")


# ---------------------------------------------------------------------------
# Local provider
# ---------------------------------------------------------------------------


class TestLocal:
    @pytest.mark.asyncio
    async def test_local_returns_empty_string(self) -> None:
        resolver = CredentialResolver(_make_settings())
        assert await resolver.resolve("local") == ""

    @pytest.mark.asyncio
    async def test_local_optional_returns_empty_string(self) -> None:
        resolver = CredentialResolver(_make_settings())
        assert await resolver.resolve_optional("local") == ""


# ---------------------------------------------------------------------------
# Unknown provider
# ---------------------------------------------------------------------------


class TestUnknownProvider:
    @pytest.mark.asyncio
    async def test_resolve_unknown_raises(self) -> None:
        resolver = CredentialResolver(_make_settings())
        with pytest.raises(CredentialError, match="Unknown provider"):
            await resolver.resolve("unknown")

    @pytest.mark.asyncio
    async def test_resolve_optional_unknown_raises(self) -> None:
        resolver = CredentialResolver(_make_settings())
        with pytest.raises(CredentialError, match="Unknown provider"):
            await resolver.resolve_optional("unknown")


# ---------------------------------------------------------------------------
# TTL cache
# ---------------------------------------------------------------------------


class TestCache:
    @pytest.mark.asyncio
    async def test_cached_value_avoids_second_db_call(self) -> None:
        repo = _mock_repo("sk-db")
        resolver = CredentialResolver(_make_settings(), credential_repo=repo)

        await resolver.resolve("openai")
        await resolver.resolve("openai")

        assert repo.get_credential.await_count == 1

    @pytest.mark.asyncio
    async def test_cache_expires_after_ttl(self) -> None:
        repo = _mock_repo("sk-db")
        resolver = CredentialResolver(
            _make_settings(),
            credential_repo=repo,
            cache_ttl=0.0,
        )

        await resolver.resolve("openai")
        await resolver.resolve("openai")

        assert repo.get_credential.await_count == 2

    @pytest.mark.asyncio
    async def test_clear_cache_invalidates(self) -> None:
        repo = _mock_repo("sk-db")
        resolver = CredentialResolver(_make_settings(), credential_repo=repo)

        await resolver.resolve("openai")
        resolver.clear_cache()
        await resolver.resolve("openai")

        assert repo.get_credential.await_count == 2


# ---------------------------------------------------------------------------
# Multiple providers
# ---------------------------------------------------------------------------


class TestMultipleProviders:
    @pytest.mark.asyncio
    async def test_cohere_resolution(self) -> None:
        settings = _make_settings(cohere_api_key="co-key")
        resolver = CredentialResolver(settings)
        assert await resolver.resolve("cohere") == "co-key"

    @pytest.mark.asyncio
    async def test_anthropic_resolution(self) -> None:
        settings = _make_settings(anthropic_api_key="sk-ant")
        resolver = CredentialResolver(settings)
        assert await resolver.resolve("anthropic") == "sk-ant"


# ---------------------------------------------------------------------------
# Base URL registry
# ---------------------------------------------------------------------------


class TestProviderBaseUrlRegistry:
    def test_contains_expected_providers(self) -> None:
        assert set(PROVIDER_BASE_URL_REGISTRY) == {
            "openai",
            "cohere",
            "anthropic",
            "azure",
            "ollama",
            "local",
        }

    def test_azure_maps_to_settings_field(self) -> None:
        assert PROVIDER_BASE_URL_REGISTRY["azure"] == "azure_openai_api_base"

    def test_ollama_maps_to_settings_field(self) -> None:
        assert PROVIDER_BASE_URL_REGISTRY["ollama"] == "ollama_api_base"

    def test_openai_maps_to_base_url_override(self) -> None:
        # openai supports a base-URL override (gateway / proxy) via
        # OPIKO_OPENAI_API_BASE.
        assert PROVIDER_BASE_URL_REGISTRY["openai"] == "openai_api_base"


# ---------------------------------------------------------------------------
# resolve_full
# ---------------------------------------------------------------------------


class TestResolveFull:
    @pytest.mark.asyncio
    async def test_resolve_full_returns_resolved_credential(self) -> None:
        settings = _make_settings(openai_api_key="sk-env")
        resolver = CredentialResolver(settings)
        result = await resolver.resolve_full("openai")
        assert isinstance(result, ResolvedCredential)
        assert result.api_key == "sk-env"
        assert result.base_url is None

    @pytest.mark.asyncio
    async def test_resolve_full_with_db_base_url(self) -> None:
        record = CredentialRecord(
            api_key="sk-db",
            base_url="https://proxy.example.com/v1",
        )
        repo = _mock_repo(get_credential_return=record)
        resolver = CredentialResolver(_make_settings(), credential_repo=repo)
        result = await resolver.resolve_full("openai")
        assert result.api_key == "sk-db"
        assert result.base_url == "https://proxy.example.com/v1"

    @pytest.mark.asyncio
    async def test_resolve_full_no_base_url(self) -> None:
        record = CredentialRecord(api_key="sk-db", base_url=None)
        repo = _mock_repo(get_credential_return=record)
        resolver = CredentialResolver(_make_settings(), credential_repo=repo)
        result = await resolver.resolve_full("openai")
        assert result.api_key == "sk-db"
        assert result.base_url is None

    @pytest.mark.asyncio
    async def test_resolve_full_env_base_url_fallback(self) -> None:
        settings = _make_settings(ollama_api_base="http://localhost:11434")
        resolver = CredentialResolver(settings)
        result = await resolver.resolve_full("ollama")
        assert result.api_key == ""
        assert result.base_url == "http://localhost:11434"

    @pytest.mark.asyncio
    async def test_resolve_full_optional_returns_none(self) -> None:
        settings = _make_settings(openai_api_key=None)
        resolver = CredentialResolver(settings)
        result = await resolver.resolve_full_optional("openai")
        assert result is None

    @pytest.mark.asyncio
    async def test_resolve_still_returns_str(self) -> None:
        settings = _make_settings(openai_api_key="sk-env")
        resolver = CredentialResolver(settings)
        result = await resolver.resolve("openai")
        assert isinstance(result, str)
        assert result == "sk-env"


# ---------------------------------------------------------------------------
# Named credential resolution
# ---------------------------------------------------------------------------


class TestNamedResolve:
    @pytest.mark.asyncio
    async def test_resolve_with_name_passes_to_repo(self) -> None:
        record = CredentialRecord(api_key="sk-named")
        repo = _mock_repo(get_credential_return=record)
        resolver = CredentialResolver(_make_settings(), credential_repo=repo)
        result = await resolver.resolve("openai", name="embed-key")
        assert result == "sk-named"
        repo.get_credential.assert_awaited_once_with("openai", "embed-key")

    @pytest.mark.asyncio
    async def test_resolve_name_none_uses_default(self) -> None:
        record = CredentialRecord(api_key="sk-default")
        repo = _mock_repo(get_credential_return=record)
        resolver = CredentialResolver(_make_settings(), credential_repo=repo)
        result = await resolver.resolve("openai")
        assert result == "sk-default"
        repo.get_credential.assert_awaited_once_with("openai", None)

    @pytest.mark.asyncio
    async def test_named_cache_separate_from_unnamed(self) -> None:
        record_named = CredentialRecord(api_key="sk-named")
        record_default = CredentialRecord(api_key="sk-default")
        repo = AsyncMock()
        repo.get_credential = AsyncMock(
            side_effect=[record_named, record_default],
        )
        resolver = CredentialResolver(_make_settings(), credential_repo=repo)

        result1 = await resolver.resolve("openai", name="embed-key")
        result2 = await resolver.resolve("openai")

        assert result1 == "sk-named"
        assert result2 == "sk-default"
        assert repo.get_credential.await_count == 2

    @pytest.mark.asyncio
    async def test_resolve_full_with_name(self) -> None:
        record = CredentialRecord(
            api_key="sk-named",
            base_url="https://proxy.example.com/v1",
        )
        repo = _mock_repo(get_credential_return=record)
        resolver = CredentialResolver(_make_settings(), credential_repo=repo)
        result = await resolver.resolve_full("openai", name="embed-key")
        assert result.api_key == "sk-named"
        assert result.base_url == "https://proxy.example.com/v1"
