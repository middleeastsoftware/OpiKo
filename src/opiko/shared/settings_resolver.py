"""SettingsResolver — DB-first resolution with TTL cache."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from loguru import logger

from opiko.shared.settings_registry import OVERRIDABLE_SETTINGS

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from opiko.shared.config import OpiKoSettings
    from opiko.shared.repositories.pg_settings import PgSettingsOverrideRepo


class SettingsResolver:
    """Wraps ``OpiKoSettings`` with DB-backed overrides.

    Attribute access checks the in-memory cache first for overridable
    settings, then falls back to the underlying ``OpiKoSettings`` instance.
    """

    def __init__(
        self,
        settings: OpiKoSettings,
        override_repo: PgSettingsOverrideRepo | None = None,
        cache_ttl: float = 60.0,
    ) -> None:
        # Use object.__setattr__ to avoid triggering __setattr__ if defined
        object.__setattr__(self, "_settings", settings)
        object.__setattr__(self, "_repo", override_repo)
        object.__setattr__(self, "_cache", {})
        object.__setattr__(self, "_cache_ts", 0.0)
        object.__setattr__(self, "_cache_ttl", cache_ttl)

    def __getattr__(self, name: str) -> Any:
        # Check DB override cache for overridable settings
        cache: dict[str, Any] = object.__getattribute__(self, "_cache")
        if name in OVERRIDABLE_SETTINGS and name in cache:
            return cache[name]
        # Delegate to OpiKoSettings
        settings: OpiKoSettings = object.__getattribute__(self, "_settings")
        return getattr(settings, name)

    def get(self, key: str) -> Any:
        """Explicit lookup — cache first, then settings."""
        cache: dict[str, Any] = object.__getattribute__(self, "_cache")
        if key in cache:
            return cache[key]
        settings: OpiKoSettings = object.__getattribute__(self, "_settings")
        return getattr(settings, key)

    def get_source(self, key: str) -> str:
        """Return the resolution source for a setting key.

        Returns ``"database"``, ``"environment"``, or ``"default"``.
        """
        cache: dict[str, Any] = object.__getattribute__(self, "_cache")
        if key in cache:
            return "database"

        settings: OpiKoSettings = object.__getattribute__(self, "_settings")
        field_info = settings.model_fields.get(key)
        if field_info is None:
            return "default"

        current = getattr(settings, key, None)
        default = field_info.default

        if current != default:
            return "environment"
        return "default"

    async def load_overrides(self) -> None:
        """Bulk-load all overrides from DB into the cache."""
        repo: PgSettingsOverrideRepo | None = object.__getattribute__(
            self, "_repo"
        )
        if repo is None:
            return

        now = time.monotonic()
        cache: dict[str, Any] = object.__getattribute__(self, "_cache")
        cache_ts: float = object.__getattribute__(self, "_cache_ts")
        cache_ttl: float = object.__getattribute__(self, "_cache_ttl")

        if cache and (now - cache_ts) < cache_ttl:
            return

        try:
            records = await repo.get_all()
            new_cache = {r.key: r.value for r in records}
            object.__setattr__(self, "_cache", new_cache)
            object.__setattr__(self, "_cache_ts", now)
        except Exception:
            logger.opt(exception=True).warning(
                "Failed to load settings overrides from DB"
            )

    def clear_cache(self) -> None:
        """Invalidate the cache, forcing a reload on next access."""
        object.__setattr__(self, "_cache", {})
        object.__setattr__(self, "_cache_ts", 0.0)

    @property
    def settings(self) -> OpiKoSettings:
        """Access the underlying OpiKoSettings instance."""
        return object.__getattribute__(self, "_settings")

    @property
    def cached_overrides(self) -> dict[str, Any]:
        """Return a copy of the current override cache."""
        cache: dict[str, Any] = object.__getattribute__(self, "_cache")
        return dict(cache)

    async def get_effective_for_collection(
        self,
        collection: str,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> dict[str, Any]:
        """Get settings with collection overrides applied.

        Resolution chain: collection settings -> global DB overrides ->
        environment -> code defaults.
        """
        from opiko.shared.repositories.pg_collection_settings import (
            PgCollectionSettingsRepo,
        )

        # Start with all overridable settings resolved through the normal chain
        effective: dict[str, Any] = {}
        for key in OVERRIDABLE_SETTINGS:
            effective[key] = self.get(key)

        # Layer collection-specific overrides on top
        repo = PgCollectionSettingsRepo(session_factory)
        collection_overrides = await repo.get_all(collection)
        effective.update(collection_overrides)

        return effective

    def resolve(
        self,
        key: str,
        collection_overrides: dict[str, Any] | None = None,
    ) -> Any:
        """Resolve a single setting key with optional collection overrides.

        If *collection_overrides* is provided and contains *key*, that value
        wins. Otherwise the normal global resolution chain applies.
        """
        if collection_overrides and key in collection_overrides:
            return collection_overrides[key]
        return self.get(key)
