"""Unified credential resolution — DB → env → error."""

from __future__ import annotations

import copy
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from loguru import logger

from opiko.shared.exceptions import CredentialError

if TYPE_CHECKING:
    from opiko.ingest.repositories.pg_credential import (
        CredentialRecord,
        PgCredentialRepo,
    )
    from opiko.shared.config import OpiKoSettings

# Canonical mapping: provider name → settings field holding the env-based key.
# "local" needs no key, so it maps to None.
PROVIDER_ENV_REGISTRY: dict[str, str | None] = {
    "openai": "openai_api_key",
    "cohere": "cohere_api_key",
    "anthropic": "anthropic_api_key",
    "azure": "azure_openai_api_key",
    "ollama": None,
    "local": None,
}

# Provider name → settings field holding the base URL.
# None means the provider uses its default endpoint.
PROVIDER_BASE_URL_REGISTRY: dict[str, str | None] = {
    "openai": "openai_api_base",
    "cohere": None,
    "anthropic": None,
    "azure": "azure_openai_api_base",
    "ollama": "ollama_api_base",
    "local": None,
}


@dataclass(frozen=True, slots=True)
class ResolvedCredential:
    """Resolved credential with API key and optional base URL."""

    api_key: str
    base_url: str | None = None


class CredentialResolver:
    """Resolve API keys with a DB-first, env-fallback chain.

    Resolution order:
      1. Encrypted DB credential (if repo available)
      2. Environment variable (via settings)
      3. ``CredentialError`` (or ``None`` for ``resolve_optional``)
    """

    def __init__(
        self,
        settings: OpiKoSettings,
        credential_repo: PgCredentialRepo | None = None,
        cache_ttl: float = 300.0,
    ) -> None:
        self._settings = settings
        self._repo = credential_repo
        self._cache_ttl = cache_ttl
        # Cache stores full CredentialRecord so both resolve() and
        # resolve_full() share a single DB lookup per TTL window.
        self._cache: dict[
            tuple[str, str | None], tuple[CredentialRecord | None, float]
        ] = {}
        # Per-request credential overrides (set via with_overrides).
        self._overrides: dict[str, str] = {}

    def with_overrides(self, overrides: dict[str, str]) -> CredentialResolver:
        """Create a shallow copy with per-request credential overrides.

        Override keys can be:
          - ``"provider_name"``  (e.g. ``"openai_my_key"``)
          - ``"provider_api_key"`` (e.g. ``"openai_api_key"``)
          - ``"provider"``       (e.g. ``"openai"``)

        The Saga proxy uses this to pass credentials it resolved on behalf
        of a tenant without touching the global resolver or DB.
        """
        resolver = copy.copy(self)
        resolver._overrides = dict(overrides)
        return resolver

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    # Providers that don't require an API key.
    _NO_KEY_PROVIDERS = frozenset({"local", "ollama"})

    async def resolve(self, provider: str, name: str | None = None) -> str:
        """Return the API key for *provider*, or raise ``CredentialError``."""
        if provider not in PROVIDER_ENV_REGISTRY:
            msg = f"Unknown provider: {provider!r}"
            raise CredentialError(msg)

        if provider in self._NO_KEY_PROVIDERS:
            return ""

        # Per-request overrides (highest priority)
        override = self._check_override(provider, name)
        if override is not None:
            return override

        # DB first
        record = await self._resolve_record_from_db(provider, name)
        if record and record.api_key:
            return record.api_key

        # Env fallback
        key = self._resolve_from_env(provider)
        if key:
            return key

        field = PROVIDER_ENV_REGISTRY[provider]
        env_hint = field.upper() if field else provider.upper()
        msg = (
            f"{provider} API key required. "
            f"Store via credential API or set OPIKO_{env_hint}."
        )
        raise CredentialError(msg)

    async def resolve_optional(
        self,
        provider: str,
        name: str | None = None,
    ) -> str | None:
        """Like ``resolve`` but returns ``None`` instead of raising."""
        if provider not in PROVIDER_ENV_REGISTRY:
            msg = f"Unknown provider: {provider!r}"
            raise CredentialError(msg)

        if provider in self._NO_KEY_PROVIDERS:
            return ""

        # Per-request overrides (highest priority)
        override = self._check_override(provider, name)
        if override is not None:
            return override

        record = await self._resolve_record_from_db(provider, name)
        if record and record.api_key:
            return record.api_key

        return self._resolve_from_env(provider)

    async def resolve_full(
        self,
        provider: str,
        name: str | None = None,
    ) -> ResolvedCredential:
        """Return API key + base_url, or raise ``CredentialError``."""
        api_key = await self.resolve(provider, name)
        base_url = await self._resolve_base_url(provider, name)
        return ResolvedCredential(api_key=api_key, base_url=base_url)

    async def resolve_full_optional(
        self,
        provider: str,
        name: str | None = None,
    ) -> ResolvedCredential | None:
        """Like ``resolve_full`` but returns ``None`` if no key found."""
        api_key = await self.resolve_optional(provider, name)
        if api_key is None:
            return None
        base_url = await self._resolve_base_url(provider, name)
        return ResolvedCredential(api_key=api_key, base_url=base_url)

    def clear_cache(self) -> None:
        """Invalidate the TTL cache (e.g. after credential rotation)."""
        self._cache.clear()

    @property
    def settings(self) -> OpiKoSettings:
        """Public access to the settings instance."""
        return self._settings

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _check_override(
        self,
        provider: str,
        name: str | None = None,
    ) -> str | None:
        """Return an override value if one matches, else ``None``.

        Lookup order (first match wins):
          1. ``provider_name``     — e.g. ``"openai_my_key"``
          2. ``provider_api_key``  — e.g. ``"openai_api_key"``
          3. ``provider``          — e.g. ``"openai"``
        """
        if not self._overrides:
            return None

        candidates: list[str] = []
        if name:
            candidates.append(f"{provider}_{name}")
        candidates.append(f"{provider}_api_key")
        candidates.append(provider)

        for key in candidates:
            if key in self._overrides:
                return self._overrides[key]
        return None

    def _check_base_url_override(self, provider: str) -> str | None:
        """Return a base_url override if one matches, else ``None``."""
        if not self._overrides:
            return None
        key = f"{provider}_base_url"
        return self._overrides.get(key)

    def _resolve_from_env(self, provider: str) -> str | None:
        field = PROVIDER_ENV_REGISTRY.get(provider)
        if field is None:
            return None
        value = getattr(self._settings, field, None)
        return value if value else None

    def _resolve_base_url_from_env(self, provider: str) -> str | None:
        field = PROVIDER_BASE_URL_REGISTRY.get(provider)
        if field is None:
            return None
        value = getattr(self._settings, field, None)
        return value if value else None

    async def _resolve_base_url(
        self,
        provider: str,
        name: str | None = None,
    ) -> str | None:
        """Resolve base_url: overrides first, then DB, then env fallback."""
        override = self._check_base_url_override(provider)
        if override is not None:
            return override
        record = await self._resolve_record_from_db(provider, name)
        if record and record.base_url:
            return record.base_url
        return self._resolve_base_url_from_env(provider)

    async def _resolve_record_from_db(
        self,
        provider: str,
        name: str | None = None,
    ) -> CredentialRecord | None:
        if self._repo is None:
            return None

        now = time.monotonic()
        cache_key = (provider, name)
        cached = self._cache.get(cache_key)
        if cached is not None:
            record, ts = cached
            if now - ts < self._cache_ttl:
                return record

        try:
            record = await self._repo.get_credential(provider, name)
        except Exception:
            logger.opt(exception=True).warning(
                "DB credential lookup failed for {provider}, falling back to env",
                provider=provider,
            )
            return None

        self._cache[cache_key] = (record, now)
        return record
