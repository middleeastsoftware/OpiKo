"""LLM-based query rewriting transformer."""

from __future__ import annotations

from opiko.generate import BaseLLMClient
from opiko.pre_retrieve.base import BaseQueryTransformer
from opiko.pre_retrieve.models import TransformedQuery


class QueryRewriter(BaseQueryTransformer):
    """Rewrites a query to be more specific and search-friendly."""

    def __init__(self, client: BaseLLMClient) -> None:
        self._client = client

    async def transform(self, query_text: str) -> list[TransformedQuery]:
        prompt = (
            "Rewrite the following search query to be more specific and "
            "search-friendly. Return only the rewritten query, nothing else.\n\n"
            f"Query: {query_text}"
        )
        rewritten = await self._client.complete(prompt)
        return [
            TransformedQuery(
                original_text=query_text,
                transformed_text=rewritten.strip(),
                strategy="rewrite",
            )
        ]
