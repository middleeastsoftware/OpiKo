"""Summarization enrichment providers."""

from __future__ import annotations

from typing import Any

from loguru import logger

from opiko.ingest.enrichment.base import BaseEnricher
from opiko.ingest.models import Chunk, EnrichmentResult
from opiko.shared.exceptions import EnricherError

_SYSTEM_PROMPT = (
    "You are a precise summarizer. Given a text chunk from a document, "
    "produce a concise summary that captures the key information. "
    "Output ONLY the summary text, nothing else."
)


class OpenAISummarizer(BaseEnricher):
    """Summarizer using OpenAI chat completions."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: str | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url
        self._client: Any = None

    def _get_client(self) -> Any:
        if self._client is None:
            from openai import AsyncOpenAI

            self._client = AsyncOpenAI(
                api_key=self._api_key,
                base_url=self._base_url,
            )
        return self._client

    @property
    def enrichment_type(self) -> str:
        return "summary"

    async def enrich(
        self,
        chunks: list[Chunk],
    ) -> list[EnrichmentResult]:
        client = self._get_client()
        results: list[EnrichmentResult] = []

        for chunk in chunks:
            try:
                response = await client.chat.completions.create(
                    model=self._model,
                    messages=[
                        {"role": "system", "content": _SYSTEM_PROMPT},
                        {"role": "user", "content": chunk.content},
                    ],
                    max_tokens=256,
                    temperature=0.0,
                )
                summary = (response.choices[0].message.content or "").strip()
                results.append(
                    EnrichmentResult(
                        chunk_id=chunk.id,
                        document_id=chunk.document_id,
                        summary=summary,
                        enrichment_versions={
                            "summary": {
                                "provider": "openai",
                                "model": self._model,
                            },
                        },
                    ),
                )
            except Exception as exc:
                logger.warning(
                    "OpenAI summary failed for chunk {id}: {err}",
                    id=chunk.id,
                    err=str(exc),
                )
                raise EnricherError(
                    f"OpenAI summary failed: {exc}",
                ) from exc

        return results


class AnthropicSummarizer(BaseEnricher):
    """Summarizer using Anthropic messages API."""

    def __init__(
        self,
        api_key: str,
        model: str = "claude-haiku-4-5-20251001",
        base_url: str | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url
        self._client: Any = None

    def _get_client(self) -> Any:
        if self._client is None:
            from anthropic import AsyncAnthropic

            self._client = AsyncAnthropic(
                api_key=self._api_key,
                base_url=self._base_url,
            )
        return self._client

    @property
    def enrichment_type(self) -> str:
        return "summary"

    async def enrich(
        self,
        chunks: list[Chunk],
    ) -> list[EnrichmentResult]:
        client = self._get_client()
        results: list[EnrichmentResult] = []

        for chunk in chunks:
            try:
                response = await client.messages.create(
                    model=self._model,
                    max_tokens=256,
                    system=_SYSTEM_PROMPT,
                    messages=[
                        {"role": "user", "content": chunk.content},
                    ],
                )
                block = response.content[0]
                summary = block.text.strip()  # type: ignore[union-attr]
                results.append(
                    EnrichmentResult(
                        chunk_id=chunk.id,
                        document_id=chunk.document_id,
                        summary=summary,
                        enrichment_versions={
                            "summary": {
                                "provider": "anthropic",
                                "model": self._model,
                            },
                        },
                    ),
                )
            except Exception as exc:
                logger.warning(
                    "Anthropic summary failed for chunk {id}: {err}",
                    id=chunk.id,
                    err=str(exc),
                )
                raise EnricherError(
                    f"Anthropic summary failed: {exc}",
                ) from exc

        return results
