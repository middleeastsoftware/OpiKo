"""Entity and keyword extraction enrichment providers."""

from __future__ import annotations

import asyncio
import importlib.util
import json
from typing import Any

from loguru import logger

from opiko.ingest.enrichment.base import BaseEnricher
from opiko.ingest.models import Chunk, EnrichmentResult
from opiko.shared.exceptions import EnricherError

_ENTITY_PROMPT = (
    "Extract named entities from the following text. "
    'Return a JSON array of strings, e.g. ["Entity1", "Entity2"]. '
    "Include people, organizations, locations, dates, and technical terms. "
    "Output ONLY the JSON array, nothing else."
)

_KEYWORD_PROMPT = (
    "Extract the most important keywords and key phrases from the following text. "
    'Return a JSON array of strings, e.g. ["keyword1", "keyword2"]. '
    "Focus on domain-specific and topically relevant terms. "
    "Output ONLY the JSON array, nothing else."
)


class KeyBERTEntityExtractor(BaseEnricher):
    """Entity extraction using KeyBERT (keyword-based approach)."""

    def __init__(self, top_n: int = 10) -> None:
        self._top_n = top_n
        self._model: Any = None

    def _get_model(self) -> Any:
        if self._model is None:
            from keybert import KeyBERT  # type: ignore[import-not-found]

            self._model = KeyBERT()
        return self._model

    @property
    def enrichment_type(self) -> str:
        return "entities"

    async def enrich(
        self,
        chunks: list[Chunk],
    ) -> list[EnrichmentResult]:
        if importlib.util.find_spec("keybert") is None:
            msg = (
                "keybert is required for KeyBERT extraction. "
                "Install with: uv add keybert"
            )
            raise EnricherError(msg)

        model = self._get_model()
        results: list[EnrichmentResult] = []

        for chunk in chunks:
            try:
                keywords = await asyncio.to_thread(
                    model.extract_keywords,
                    chunk.content,
                    keyphrase_ngram_range=(1, 3),
                    stop_words="english",
                    top_n=self._top_n,
                )
                entities = [kw for kw, _ in keywords]
                results.append(
                    EnrichmentResult(
                        chunk_id=chunk.id,
                        document_id=chunk.document_id,
                        entities=entities,
                        enrichment_versions={
                            "entities": {
                                "provider": "keybert",
                            },
                        },
                    ),
                )
            except Exception as exc:
                logger.warning(
                    "KeyBERT entity extraction failed for chunk {id}: {err}",
                    id=chunk.id,
                    err=str(exc),
                )
                raise EnricherError(
                    f"KeyBERT entity extraction failed: {exc}",
                ) from exc

        return results


class KeyBERTKeywordExtractor(BaseEnricher):
    """Keyword extraction using KeyBERT."""

    def __init__(self, top_n: int = 10) -> None:
        self._top_n = top_n
        self._model: Any = None

    def _get_model(self) -> Any:
        if self._model is None:
            from keybert import KeyBERT  # type: ignore[import-not-found]

            self._model = KeyBERT()
        return self._model

    @property
    def enrichment_type(self) -> str:
        return "keywords"

    async def enrich(
        self,
        chunks: list[Chunk],
    ) -> list[EnrichmentResult]:
        if importlib.util.find_spec("keybert") is None:
            msg = (
                "keybert is required for KeyBERT extraction. "
                "Install with: uv add keybert"
            )
            raise EnricherError(msg)

        model = self._get_model()
        results: list[EnrichmentResult] = []

        for chunk in chunks:
            try:
                keywords = await asyncio.to_thread(
                    model.extract_keywords,
                    chunk.content,
                    keyphrase_ngram_range=(1, 2),
                    stop_words="english",
                    top_n=self._top_n,
                )
                kw_list = [kw for kw, _ in keywords]
                results.append(
                    EnrichmentResult(
                        chunk_id=chunk.id,
                        document_id=chunk.document_id,
                        keywords=kw_list,
                        enrichment_versions={
                            "keywords": {
                                "provider": "keybert",
                            },
                        },
                    ),
                )
            except Exception as exc:
                logger.warning(
                    "KeyBERT keyword extraction failed for chunk {id}: {err}",
                    id=chunk.id,
                    err=str(exc),
                )
                raise EnricherError(
                    f"KeyBERT keyword extraction failed: {exc}",
                ) from exc

        return results


def _parse_json_list(text: str) -> list[str]:
    """Parse a JSON array of strings from LLM output."""
    text = text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        text = "\n".join(lines[1:-1]).strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [str(item) for item in parsed]
    except json.JSONDecodeError:
        pass
    items = text.strip("[]").split(",")
    return [item.strip().strip('"') for item in items if item.strip()]


class LLMEntityExtractor(BaseEnricher):
    """Entity extraction using OpenAI/Anthropic LLM."""

    def __init__(
        self,
        api_key: str,
        provider: str = "openai",
        model: str = "gpt-4o-mini",
        base_url: str | None = None,
    ) -> None:
        self._api_key = api_key
        self._provider = provider
        self._model = model
        self._base_url = base_url
        self._client: Any = None

    def _get_client(self) -> Any:
        if self._client is None:
            if self._provider == "anthropic":
                from anthropic import AsyncAnthropic

                self._client = AsyncAnthropic(
                    api_key=self._api_key,
                    base_url=self._base_url,
                )
            else:
                from openai import AsyncOpenAI

                self._client = AsyncOpenAI(
                    api_key=self._api_key,
                    base_url=self._base_url,
                )
        return self._client

    @property
    def enrichment_type(self) -> str:
        return "entities"

    async def enrich(
        self,
        chunks: list[Chunk],
    ) -> list[EnrichmentResult]:
        results: list[EnrichmentResult] = []

        for chunk in chunks:
            try:
                text = await self._call_llm(chunk.content)
                entities = _parse_json_list(text)
                results.append(
                    EnrichmentResult(
                        chunk_id=chunk.id,
                        document_id=chunk.document_id,
                        entities=entities,
                        enrichment_versions={
                            "entities": {
                                "provider": self._provider,
                                "model": self._model,
                            },
                        },
                    ),
                )
            except Exception as exc:
                logger.warning(
                    "LLM entity extraction failed for chunk {id}: {err}",
                    id=chunk.id,
                    err=str(exc),
                )
                raise EnricherError(
                    f"LLM entity extraction failed: {exc}",
                ) from exc

        return results

    async def _call_llm(self, content: str) -> str:
        client = self._get_client()
        if self._provider == "anthropic":
            resp = await client.messages.create(
                model=self._model,
                max_tokens=512,
                system=_ENTITY_PROMPT,
                messages=[{"role": "user", "content": content}],
            )
            block = resp.content[0]
            return block.text  # type: ignore[union-attr]

        resp = await client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": _ENTITY_PROMPT},
                {"role": "user", "content": content},
            ],
            max_tokens=512,
            temperature=0.0,
        )
        return resp.choices[0].message.content or "[]"


class LLMKeywordExtractor(BaseEnricher):
    """Keyword extraction using OpenAI/Anthropic LLM."""

    def __init__(
        self,
        api_key: str,
        provider: str = "openai",
        model: str = "gpt-4o-mini",
        base_url: str | None = None,
    ) -> None:
        self._api_key = api_key
        self._provider = provider
        self._model = model
        self._base_url = base_url
        self._client: Any = None

    def _get_client(self) -> Any:
        if self._client is None:
            if self._provider == "anthropic":
                from anthropic import AsyncAnthropic

                self._client = AsyncAnthropic(
                    api_key=self._api_key,
                    base_url=self._base_url,
                )
            else:
                from openai import AsyncOpenAI

                self._client = AsyncOpenAI(
                    api_key=self._api_key,
                    base_url=self._base_url,
                )
        return self._client

    @property
    def enrichment_type(self) -> str:
        return "keywords"

    async def enrich(
        self,
        chunks: list[Chunk],
    ) -> list[EnrichmentResult]:
        results: list[EnrichmentResult] = []

        for chunk in chunks:
            try:
                text = await self._call_llm(chunk.content)
                keywords = _parse_json_list(text)
                results.append(
                    EnrichmentResult(
                        chunk_id=chunk.id,
                        document_id=chunk.document_id,
                        keywords=keywords,
                        enrichment_versions={
                            "keywords": {
                                "provider": self._provider,
                                "model": self._model,
                            },
                        },
                    ),
                )
            except Exception as exc:
                logger.warning(
                    "LLM keyword extraction failed for chunk {id}: {err}",
                    id=chunk.id,
                    err=str(exc),
                )
                raise EnricherError(
                    f"LLM keyword extraction failed: {exc}",
                ) from exc

        return results

    async def _call_llm(self, content: str) -> str:
        client = self._get_client()
        if self._provider == "anthropic":
            resp = await client.messages.create(
                model=self._model,
                max_tokens=512,
                system=_KEYWORD_PROMPT,
                messages=[{"role": "user", "content": content}],
            )
            block = resp.content[0]
            return block.text  # type: ignore[union-attr]

        resp = await client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": _KEYWORD_PROMPT},
                {"role": "user", "content": content},
            ],
            max_tokens=512,
            temperature=0.0,
        )
        return resp.choices[0].message.content or "[]"
