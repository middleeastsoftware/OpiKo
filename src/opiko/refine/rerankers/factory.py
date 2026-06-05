"""Factory for creating reranker instances."""

from __future__ import annotations

from typing import TYPE_CHECKING

from opiko.refine.rerankers.base import BaseReranker
from opiko.shared.config import OpiKoSettings

if TYPE_CHECKING:
    from opiko.shared.credentials import CredentialResolver
    from opiko.shared.settings_resolver import SettingsResolver

_SUPPORTED_RERANKER_PROVIDERS = ["cohere", "cross_encoder", "llm"]


async def get_reranker(
    provider: str,
    settings: OpiKoSettings | SettingsResolver,
    resolver: CredentialResolver | None = None,
    **kwargs: object,
) -> BaseReranker | None:
    """Create a reranker for the given provider.

    Args:
        provider: One of 'cohere', 'cross_encoder', 'llm'.
        settings: Application settings (API keys, model names).
        resolver: Credential resolver (DB → env). Optional.
        **kwargs: Additional provider-specific overrides.

    Returns:
        A configured BaseReranker instance.

    Raises:
        ValueError: If the provider is not supported.
    """
    if provider == "cohere":
        from opiko.refine.rerankers.cohere import CohereReranker

        api_key: str
        if resolver is not None:
            cred_name = settings.rerank_credential_name
            cred = await resolver.resolve_full_optional(
                "cohere",
                name=cred_name,
            )
            api_key = (
                cred.api_key
                if cred
                else str(kwargs.get("api_key") or settings.cohere_api_key or "")
            )
        else:
            api_key = str(kwargs.get("api_key") or settings.cohere_api_key or "")

        # Skip reranker if no API key is configured
        if not api_key:
            import logging

            logging.getLogger("opiko.refine.rerankers.factory").warning(
                "Cohere reranker skipped: no API key configured. "
                "Set COHERE_API_KEY or configure a rerank credential."
            )
            return None  # type: ignore[return-value]

        model = str(
            kwargs.get("model") or settings.refine_rerank_model or "rerank-v3.5"
        )
        return CohereReranker(api_key=api_key, model=model)

    if provider == "cross_encoder":
        from opiko.refine.rerankers.cross_encoder import CrossEncoderReranker

        model_name = str(
            kwargs.get("model")
            or settings.refine_rerank_model
            or "cross-encoder/ms-marco-MiniLM-L-6-v2"
        )
        return CrossEncoderReranker(model_name=model_name)

    if provider == "llm":
        from opiko.refine.rerankers.llm import LLMReranker

        llm_provider = str(
            kwargs.get("llm_provider") or settings.enrichment_summary_provider
        )
        api_base: str | None = None

        if resolver is not None:
            cred_name = settings.rerank_credential_name
            cred = await resolver.resolve_full_optional(
                llm_provider,
                name=cred_name,
            )
            if cred:
                api_key = cred.api_key
                api_base = cred.base_url
            else:
                api_key = str(
                    kwargs.get("api_key")
                    or settings.openai_api_key
                    or settings.anthropic_api_key
                    or ""
                )
        else:
            api_key = str(
                kwargs.get("api_key")
                or settings.openai_api_key
                or settings.anthropic_api_key
                or ""
            )

        raw_model = kwargs.get("model") or settings.refine_rerank_model
        llm_model = str(raw_model) if raw_model else None
        return LLMReranker(
            provider=llm_provider,
            api_key=api_key,
            model=llm_model,
            api_base=api_base,
        )

    msg = (
        f"Unsupported reranker provider: {provider!r}. "
        f"Supported: {_SUPPORTED_RERANKER_PROVIDERS}"
    )
    raise ValueError(msg)
