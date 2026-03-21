"""Tests for SettingsResolver."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from opiko.shared.config import OpiKoSettings
from opiko.shared.settings_resolver import SettingsResolver


def _make_settings(**kwargs: object) -> OpiKoSettings:
    defaults = {"pg_password": "test"}
    defaults.update(kwargs)
    return OpiKoSettings(**defaults)  # type: ignore[arg-type]


def _make_override_record(key: str, value: object):
    """Create a simple mock override record."""

    class _Rec:
        def __init__(self, k, v):
            self.key = k
            self.value = v

    return _Rec(key, value)


class TestGetattr:
    def test_delegates_non_overridable(self) -> None:
        settings = _make_settings(pg_host="myhost")
        resolver = SettingsResolver(settings)
        assert resolver.pg_host == "myhost"

    def test_returns_default_for_overridable_without_cache(self) -> None:
        settings = _make_settings()
        resolver = SettingsResolver(settings)
        assert resolver.retrieve_top_k == 5

    def test_returns_cached_override(self) -> None:
        settings = _make_settings()
        resolver = SettingsResolver(settings)
        # Manually set cache
        object.__getattribute__(resolver, "_cache")["retrieve_top_k"] = 20
        assert resolver.retrieve_top_k == 20

    def test_non_overridable_ignores_cache(self) -> None:
        settings = _make_settings(pg_host="real_host")
        resolver = SettingsResolver(settings)
        # Even if pg_host is somehow in cache, it's not in OVERRIDABLE_SETTINGS
        object.__getattribute__(resolver, "_cache")["pg_host"] = "hacked"
        assert resolver.pg_host == "real_host"


class TestGet:
    def test_get_from_cache(self) -> None:
        settings = _make_settings()
        resolver = SettingsResolver(settings)
        object.__getattribute__(resolver, "_cache")["retrieve_top_k"] = 42
        assert resolver.get("retrieve_top_k") == 42

    def test_get_fallback_to_settings(self) -> None:
        settings = _make_settings()
        resolver = SettingsResolver(settings)
        assert resolver.get("retrieve_top_k") == 5


class TestGetSource:
    def test_database_when_in_cache(self) -> None:
        settings = _make_settings()
        resolver = SettingsResolver(settings)
        object.__getattribute__(resolver, "_cache")["retrieve_top_k"] = 10
        assert resolver.get_source("retrieve_top_k") == "database"

    def test_environment_when_differs_from_default(self) -> None:
        settings = _make_settings(retrieve_top_k=20)
        resolver = SettingsResolver(settings)
        assert resolver.get_source("retrieve_top_k") == "environment"

    def test_default_when_matches_default(self) -> None:
        settings = _make_settings()
        resolver = SettingsResolver(settings)
        assert resolver.get_source("retrieve_top_k") == "default"


class TestLoadOverrides:
    @pytest.mark.asyncio
    async def test_loads_from_repo(self) -> None:
        settings = _make_settings()
        repo = AsyncMock()
        repo.get_all = AsyncMock(
            return_value=[
                _make_override_record("retrieve_top_k", 15),
                _make_override_record("retrieve_score_threshold", 0.5),
            ]
        )
        resolver = SettingsResolver(settings, override_repo=repo)
        await resolver.load_overrides()

        assert resolver.retrieve_top_k == 15
        assert resolver.retrieve_score_threshold == 0.5

    @pytest.mark.asyncio
    async def test_graceful_degradation_on_db_error(self) -> None:
        settings = _make_settings()
        repo = AsyncMock()
        repo.get_all = AsyncMock(side_effect=RuntimeError("DB down"))
        resolver = SettingsResolver(settings, override_repo=repo)

        # Should not raise
        await resolver.load_overrides()
        # Falls back to settings defaults
        assert resolver.retrieve_top_k == 5

    @pytest.mark.asyncio
    async def test_skips_reload_within_ttl(self) -> None:
        settings = _make_settings()
        repo = AsyncMock()
        repo.get_all = AsyncMock(
            return_value=[_make_override_record("retrieve_top_k", 15)]
        )
        resolver = SettingsResolver(settings, override_repo=repo, cache_ttl=300.0)

        await resolver.load_overrides()
        assert repo.get_all.call_count == 1

        # Second call within TTL should skip
        await resolver.load_overrides()
        assert repo.get_all.call_count == 1

    @pytest.mark.asyncio
    async def test_no_repo_is_noop(self) -> None:
        settings = _make_settings()
        resolver = SettingsResolver(settings, override_repo=None)
        await resolver.load_overrides()
        assert resolver.retrieve_top_k == 5


class TestClearCache:
    def test_clears_cache(self) -> None:
        settings = _make_settings()
        resolver = SettingsResolver(settings)
        object.__getattribute__(resolver, "_cache")["retrieve_top_k"] = 99
        resolver.clear_cache()
        assert resolver.retrieve_top_k == 5

    @pytest.mark.asyncio
    async def test_clear_allows_reload(self) -> None:
        settings = _make_settings()
        repo = AsyncMock()
        repo.get_all = AsyncMock(
            return_value=[_make_override_record("retrieve_top_k", 15)]
        )
        resolver = SettingsResolver(settings, override_repo=repo, cache_ttl=300.0)

        await resolver.load_overrides()
        resolver.clear_cache()
        await resolver.load_overrides()
        assert repo.get_all.call_count == 2


class TestSettingsProperty:
    def test_returns_underlying_settings(self) -> None:
        settings = _make_settings()
        resolver = SettingsResolver(settings)
        assert resolver.settings is settings


class TestCachedOverrides:
    def test_returns_copy(self) -> None:
        settings = _make_settings()
        resolver = SettingsResolver(settings)
        object.__getattribute__(resolver, "_cache")["retrieve_top_k"] = 42
        overrides = resolver.cached_overrides
        assert overrides == {"retrieve_top_k": 42}
        # Ensure it's a copy
        overrides["new_key"] = "x"
        assert "new_key" not in resolver.cached_overrides
