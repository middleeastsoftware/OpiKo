"""Factory for creating enrichment providers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from opiko.ingest.enrichment.base import BaseEnricher
from opiko.shared.exceptions import CredentialError, EnricherError

if TYPE_CHECKING:
    from opiko.ingest.models import EnrichmentConfig
    from opiko.shared.config import OpiKoSettings
    from opiko.shared.credentials import CredentialResolver


async def get_enrichers(
    settings: OpiKoSettings,
    enrich_config: EnrichmentConfig | None = None,
    enrich_type: str | None = None,
    resolver: CredentialResolver | None = None,
) -> list[BaseEnricher]:
    """Create enrichers based on settings and optional profile config.

    Args:
        settings: Application settings.
        enrich_config: Optional profile-level enrichment config.
        enrich_type: Optional filter — 'summary', 'entities', or 'keywords'.
        resolver: Credential resolver (DB → env). Created automatically if None.

    Returns:
        List of configured enricher instances.
    """
    if resolver is None:
        from opiko.shared.credentials import CredentialResolver as _CR

        resolver = _CR(settings)

    enrichers: list[BaseEnricher] = []

    want_summary = enrich_type in (None, "summary")
    want_entities = enrich_type in (None, "entities")
    want_keywords = enrich_type in (None, "keywords")

    if enrich_config is not None:
        if not enrich_config.summary_enabled:
            want_summary = False
        if not enrich_config.entities_enabled:
            want_entities = False
        if not enrich_config.keywords_enabled:
            want_keywords = False

    if want_summary:
        enrichers.append(await _build_summarizer(settings, resolver))

    if want_entities:
        enrichers.append(await _build_entity_extractor(settings, resolver))

    if want_keywords:
        enrichers.append(await _build_keyword_extractor(settings, resolver))

    return enrichers


async def _build_summarizer(
    settings: OpiKoSettings,
    resolver: CredentialResolver,
) -> BaseEnricher:
    provider = settings.enrichment_summary_provider
    cred_name = settings.enrichment_credential_name

    if provider == "openai":
        try:
            cred = await resolver.resolve_full("openai", name=cred_name)
        except CredentialError as exc:
            raise EnricherError(str(exc)) from exc

        from opiko.ingest.enrichment.summarizer import (
            OpenAISummarizer,
        )

        return OpenAISummarizer(
            api_key=cred.api_key,
            model=settings.enrichment_summary_model,
            base_url=cred.base_url,
        )

    if provider == "anthropic":
        try:
            cred = await resolver.resolve_full("anthropic", name=cred_name)
        except CredentialError as exc:
            raise EnricherError(str(exc)) from exc

        from opiko.ingest.enrichment.summarizer import (
            AnthropicSummarizer,
        )

        return AnthropicSummarizer(
            api_key=cred.api_key,
            model=settings.enrichment_summary_model,
            base_url=cred.base_url,
        )

    msg = f"Unknown summary provider: {provider!r}"
    raise EnricherError(msg)


async def _build_entity_extractor(
    settings: OpiKoSettings,
    resolver: CredentialResolver,
) -> BaseEnricher:
    provider = settings.enrichment_entities_provider
    cred_name = settings.enrichment_credential_name

    if provider == "keybert":
        from opiko.ingest.enrichment.extractor import (
            KeyBERTEntityExtractor,
        )

        return KeyBERTEntityExtractor()

    if provider == "llm":
        try:
            cred = await resolver.resolve_full("openai", name=cred_name)
        except CredentialError as exc:
            raise EnricherError(str(exc)) from exc

        from opiko.ingest.enrichment.extractor import (
            LLMEntityExtractor,
        )

        return LLMEntityExtractor(
            api_key=cred.api_key,
            model=settings.enrichment_summary_model,
            base_url=cred.base_url,
        )

    msg = f"Unknown entities provider: {provider!r}"
    raise EnricherError(msg)


async def _build_keyword_extractor(
    settings: OpiKoSettings,
    resolver: CredentialResolver,
) -> BaseEnricher:
    provider = settings.enrichment_keywords_provider
    cred_name = settings.enrichment_credential_name

    if provider == "keybert":
        from opiko.ingest.enrichment.extractor import (
            KeyBERTKeywordExtractor,
        )

        return KeyBERTKeywordExtractor()

    if provider == "llm":
        try:
            cred = await resolver.resolve_full("openai", name=cred_name)
        except CredentialError as exc:
            raise EnricherError(str(exc)) from exc

        from opiko.ingest.enrichment.extractor import (
            LLMKeywordExtractor,
        )

        return LLMKeywordExtractor(
            api_key=cred.api_key,
            model=settings.enrichment_summary_model,
            base_url=cred.base_url,
        )

    msg = f"Unknown keywords provider: {provider!r}"
    raise EnricherError(msg)
