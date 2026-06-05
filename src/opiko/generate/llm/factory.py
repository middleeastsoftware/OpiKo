"""Factory for creating LLM client instances."""

from __future__ import annotations

from typing import TYPE_CHECKING

from opiko.generate.llm.base import BaseLLMClient
from opiko.generate.llm.litellm_client import LiteLLMClient
from opiko.shared.config import OpiKoSettings
from opiko.shared.exceptions import CredentialError

if TYPE_CHECKING:
    from opiko.shared.credentials import CredentialResolver
    from opiko.shared.settings_resolver import SettingsResolver

_SUPPORTED_LLM_PROVIDERS = ["openai", "anthropic", "azure", "cohere", "ollama"]


async def get_llm_client(
    model: str,
    settings: OpiKoSettings | SettingsResolver,
    temperature: float = 0.7,
    max_tokens: int = 1000,
    resolver: CredentialResolver | None = None,
) -> BaseLLMClient:
    """Create an LLM client for the given model string.

    When a resolver is provided, credentials are resolved via DB → env chain.
    Otherwise falls back to reading directly from settings (legacy behavior).
    """
    provider = model.split("/")[0] if "/" in model else "openai"

    if provider not in _SUPPORTED_LLM_PROVIDERS:
        msg = (
            f"Unsupported provider prefix: {provider!r}. "
            f"Supported: {_SUPPORTED_LLM_PROVIDERS}"
        )
        raise ValueError(msg)

    api_key: str | None = None
    api_base: str | None = None

    if resolver is not None:
        cred_name = settings.llm_credential_name
        try:
            cred = await resolver.resolve_full_optional(provider, name=cred_name)
        except CredentialError:
            cred = None

        if cred is not None:
            api_key = cred.api_key or None
            api_base = cred.base_url
        else:
            api_key, api_base = _resolve_from_settings(provider, settings)
    else:
        api_key, api_base = _resolve_from_settings(provider, settings)

    return LiteLLMClient(
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        api_key=api_key,
        api_base=api_base,
        timeout=settings.llm_request_timeout,
    )


def _resolve_from_settings(
    provider: str,
    settings: OpiKoSettings | SettingsResolver,
) -> tuple[str | None, str | None]:
    """Legacy settings-based resolution (no DB)."""
    api_key: str | None = None
    api_base: str | None = None

    if provider == "openai":
        api_key = settings.openai_api_key
    elif provider == "anthropic":
        api_key = settings.anthropic_api_key
    elif provider == "azure":
        api_key = settings.azure_openai_api_key
        api_base = settings.azure_openai_api_base
    elif provider == "cohere":
        api_key = settings.cohere_api_key
    elif provider == "ollama":
        api_key = None
        api_base = settings.ollama_api_base

    return api_key, api_base
