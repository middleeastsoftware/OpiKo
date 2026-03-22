"""LLM-based query router using structured JSON output."""

from __future__ import annotations

from opiko.generate import BaseLLMClient
from opiko.route.base import BaseRouter
from opiko.route.models import RouteDecision


class LLMRouter(BaseRouter):
    """Classify queries by asking an LLM to return structured JSON."""

    def __init__(self, client: BaseLLMClient) -> None:
        self._client = client

    async def route(self, query_text: str) -> RouteDecision:
        """Ask the LLM to classify the query into a search strategy."""
        prompt = (
            "Classify this search query. Return JSON with:\n"
            '- "strategy": "vector" (semantic), "keyword" (exact match), '
            'or "hybrid" (both)\n'
            '- "confidence": 0.0 to 1.0\n'
            '- "reasoning": one sentence why\n\n'
            f"Query: {query_text}"
        )
        result = await self._client.complete_json(prompt)
        return RouteDecision(
            strategy=result.get("strategy", "vector"),
            confidence=float(result.get("confidence", 0.5)),
            reasoning=result.get("reasoning", ""),
        )
