"""Multi-query expansion transformer."""

from __future__ import annotations

from opiko.generate import BaseLLMClient
from opiko.pre_retrieve.base import BaseQueryTransformer
from opiko.pre_retrieve.models import TransformedQuery


class MultiQueryTransformer(BaseQueryTransformer):
    """Generates multiple search queries capturing different facets of a question.

    The LLM produces a JSON array of query strings.  Each query is returned
    as a separate ``TransformedQuery`` so downstream code can run parallel
    vector searches and merge results via Reciprocal Rank Fusion.
    """

    def __init__(self, client: BaseLLMClient, max_queries: int = 5) -> None:
        self._client = client
        self._max_queries = max_queries

    async def transform(self, query_text: str) -> list[TransformedQuery]:
        prompt = (
            f"Generate {self._max_queries} different search queries that capture "
            "different aspects of this question. "
            "Return as a JSON array of strings.\n\n"
            f"Question: {query_text}"
        )
        result = await self._client.complete_json(prompt)
        queries: list[str] = (
            result if isinstance(result, list) else result.get("queries", [])
        )
        return [
            TransformedQuery(
                original_text=query_text,
                transformed_text=q,
                strategy="multi_query",
            )
            for q in queries[: self._max_queries]
        ]
