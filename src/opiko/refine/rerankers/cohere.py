"""Cohere reranker implementation."""

from __future__ import annotations

import logging

import cohere
from opentelemetry import trace
from tenacity import (
    before_sleep_log,
    retry,
    stop_after_attempt,
    wait_exponential_jitter,
)

from opiko.refine.rerankers.base import BaseReranker
from opiko.retrieve.models import EnrichedResult

tracer = trace.get_tracer(__name__)
_retry_logger = logging.getLogger("opiko.refine.rerankers.cohere")


class CohereReranker(BaseReranker):
    """Rerank chunks using the Cohere Rerank API."""

    def __init__(
        self,
        api_key: str,
        model: str = "rerank-v3.5",
    ) -> None:
        self._client = cohere.AsyncClientV2(api_key=api_key)
        self._model = model

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential_jitter(initial=1, max=10),
        before_sleep=before_sleep_log(_retry_logger, logging.WARNING),
        reraise=True,
    )
    async def _rerank_with_retry(
        self, query: str, documents: list[str],
    ) -> cohere.V2RerankResponse:
        return await self._client.rerank(
            query=query,
            documents=documents,
            model=self._model,
        )

    async def rerank(
        self,
        query: str,
        chunks: list[EnrichedResult],
    ) -> list[tuple[EnrichedResult, float]]:
        with tracer.start_as_current_span("refine.rerank.cohere") as span:
            span.set_attribute("query_length", len(query))
            span.set_attribute("input_count", len(chunks))
            span.set_attribute("model", self._model)

            documents = [c.content for c in chunks]
            response = await self._rerank_with_retry(query, documents)

            scored = [
                (chunks[r.index], r.relevance_score)
                for r in response.results
            ]
            scored.sort(key=lambda x: x[1], reverse=True)
            return scored
