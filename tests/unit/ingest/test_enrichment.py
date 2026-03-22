"""Tests for enrichment base, scheduler, and providers."""

from __future__ import annotations

import pytest

from opiko.ingest.enrichment.base import BaseEnricher
from opiko.ingest.enrichment.extractor import _parse_json_list
from opiko.ingest.enrichment.scheduler import get_enrichers
from opiko.ingest.models import EnrichmentConfig
from opiko.shared.config import OpiKoSettings
from opiko.shared.credentials import CredentialResolver
from opiko.shared.exceptions import EnricherError


def _make_settings(**kwargs: object) -> OpiKoSettings:
    defaults = {
        "pg_password": "test",
        "openai_api_key": "sk-test",
    }
    defaults.update(kwargs)
    return OpiKoSettings(**defaults)  # type: ignore[arg-type]


def _make_resolver(**kwargs: object) -> CredentialResolver:
    settings = _make_settings(**kwargs)
    return CredentialResolver(settings)


class TestBaseEnricher:
    def test_is_abstract(self) -> None:
        with pytest.raises(TypeError):
            BaseEnricher()  # type: ignore[abstract]


class TestGetEnrichers:
    @pytest.mark.asyncio
    async def test_returns_all_types_by_default(self) -> None:
        settings = _make_settings()
        resolver = _make_resolver(openai_api_key="sk-test")
        enrichers = await get_enrichers(settings, resolver=resolver)
        types = {e.enrichment_type for e in enrichers}
        assert types == {"summary", "entities", "keywords"}

    @pytest.mark.asyncio
    async def test_filter_by_type(self) -> None:
        settings = _make_settings()
        resolver = _make_resolver(openai_api_key="sk-test")
        enrichers = await get_enrichers(
            settings,
            enrich_type="summary",
            resolver=resolver,
        )
        assert len(enrichers) == 1
        assert enrichers[0].enrichment_type == "summary"

    @pytest.mark.asyncio
    async def test_profile_disables_types(self) -> None:
        settings = _make_settings()
        resolver = _make_resolver(openai_api_key="sk-test")
        config = EnrichmentConfig(
            summary_enabled=True,
            entities_enabled=False,
            keywords_enabled=False,
        )
        enrichers = await get_enrichers(
            settings,
            enrich_config=config,
            resolver=resolver,
        )
        assert len(enrichers) == 1
        assert enrichers[0].enrichment_type == "summary"

    @pytest.mark.asyncio
    async def test_unknown_provider_raises(self) -> None:
        settings = _make_settings(
            enrichment_summary_provider="unknown",
        )
        resolver = _make_resolver(openai_api_key="sk-test")
        with pytest.raises(EnricherError, match="Unknown"):
            await get_enrichers(
                settings,
                enrich_type="summary",
                resolver=resolver,
            )

    @pytest.mark.asyncio
    async def test_missing_api_key_raises(self) -> None:
        settings = _make_settings(openai_api_key=None)
        resolver = _make_resolver(openai_api_key=None)
        with pytest.raises(
            EnricherError,
            match="API key required",
        ):
            await get_enrichers(
                settings,
                enrich_type="summary",
                resolver=resolver,
            )

    @pytest.mark.asyncio
    async def test_anthropic_provider(self) -> None:
        settings = _make_settings(
            enrichment_summary_provider="anthropic",
            anthropic_api_key="sk-ant-test",
        )
        resolver = _make_resolver(
            enrichment_summary_provider="anthropic",
            anthropic_api_key="sk-ant-test",
        )
        enrichers = await get_enrichers(
            settings,
            enrich_type="summary",
            resolver=resolver,
        )
        assert len(enrichers) == 1
        assert enrichers[0].enrichment_type == "summary"

    @pytest.mark.asyncio
    async def test_llm_entity_provider(self) -> None:
        settings = _make_settings(
            enrichment_entities_provider="llm",
        )
        resolver = _make_resolver(openai_api_key="sk-test")
        enrichers = await get_enrichers(
            settings,
            enrich_type="entities",
            resolver=resolver,
        )
        assert len(enrichers) == 1
        assert enrichers[0].enrichment_type == "entities"


class TestParseJsonList:
    def test_valid_json_array(self) -> None:
        assert _parse_json_list('["a", "b"]') == ["a", "b"]

    def test_code_block(self) -> None:
        text = '```json\n["x", "y"]\n```'
        assert _parse_json_list(text) == ["x", "y"]

    def test_fallback_comma_separated(self) -> None:
        result = _parse_json_list("a, b, c")
        assert result == ["a", "b", "c"]

    def test_empty(self) -> None:
        assert _parse_json_list("[]") == []
