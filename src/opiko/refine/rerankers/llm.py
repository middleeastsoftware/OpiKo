"""LLM-based reranker using OpenAI or Anthropic APIs."""

from __future__ import annotations

import asyncio
from typing import Any

from loguru import logger
from opentelemetry import trace

from opiko.refine.rerankers.base import BaseReranker
from opiko.retrieve.models import EnrichedResult

tracer = trace.get_tracer(__name__)

_RELEVANCE_PROMPT = (
    "Rate the relevance of the following passage to the query "
    "on a scale of 0.0 to 1.0.\n"
    "Respond with a single float and nothing else.\n\n"
    "Query: {query}\n"
    "Passage: {content}"
)


class LLMReranker(BaseReranker):
    """Rerank chunks by prompting an LLM for relevance scores.

    Supports 'openai' and 'anthropic' providers.
    Processes chunks in async batches to control concurrency.
    """

    def __init__(
        self,
        provider: str,
        api_key: str,
        model: str | None = None,
        batch_size: int = 5,
    ) -> None:
        self._provider = provider
        self._api_key = api_key
        self._batch_size = batch_size
        self._client: Any = None

        if provider == "openai":
            import openai

            self._client = openai.AsyncOpenAI(api_key=api_key)
            self._model = model or "gpt-4o-mini"
        elif provider == "anthropic":
            import anthropic

            self._client = anthropic.AsyncAnthropic(api_key=api_key)
            self._model = model or "claude-sonnet-4-5-20250514"
        else:
            msg = f"Unsupported LLM provider: {provider}. Use 'openai' or 'anthropic'."
            raise ValueError(msg)

    async def _score_chunk_openai(
        self, query: str, content: str,
    ) -> float:
        prompt = _RELEVANCE_PROMPT.format(query=query, content=content)
        response = await self._client.chat.completions.create(
            model=self._model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=10,
            temperature=0.0,
        )
        raw = response.choices[0].message.content or ""
        return self._parse_score(raw)

    async def _score_chunk_anthropic(
        self, query: str, content: str,
    ) -> float:
        prompt = _RELEVANCE_PROMPT.format(query=query, content=content)
        response = await self._client.messages.create(
            model=self._model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=10,
        )
        raw = response.content[0].text if response.content else ""
        return self._parse_score(raw)

    @staticmethod
    def _parse_score(raw: str) -> float:
        try:
            score = float(raw.strip())
            return max(0.0, min(1.0, score))
        except (ValueError, TypeError):
            logger.warning("Unparseable LLM relevance score: {raw}", raw=raw)
            return 0.0

    async def rerank(
        self,
        query: str,
        chunks: list[EnrichedResult],
    ) -> list[tuple[EnrichedResult, float]]:
        with tracer.start_as_current_span("refine.rerank.llm") as span:
            span.set_attribute("query_length", len(query))
            span.set_attribute("input_count", len(chunks))
            span.set_attribute("provider", self._provider)
            span.set_attribute("model", self._model)

            score_fn = (
                self._score_chunk_openai
                if self._provider == "openai"
                else self._score_chunk_anthropic
            )

            # Process in batches to control concurrency
            scores: list[float] = [0.0] * len(chunks)
            for batch_start in range(0, len(chunks), self._batch_size):
                batch = chunks[batch_start : batch_start + self._batch_size]
                batch_scores = await asyncio.gather(
                    *(score_fn(query, c.content) for c in batch)
                )
                for i, s in enumerate(batch_scores):
                    scores[batch_start + i] = s

            scored = list(zip(chunks, scores, strict=True))
            scored.sort(key=lambda x: x[1], reverse=True)
            return scored
