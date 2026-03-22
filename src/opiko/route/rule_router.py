"""Rule-based query router using heuristics."""

from __future__ import annotations

import re

from opiko.route.base import BaseRouter
from opiko.route.models import RouteDecision


class RuleRouter(BaseRouter):
    """Classify queries using simple pattern-matching rules."""

    async def route(self, query_text: str) -> RouteDecision:
        """Route based on surface-level query patterns."""
        # Quoted terms suggest exact-match / keyword search
        if re.search(r'"[^"]+"', query_text):
            return RouteDecision(
                strategy="keyword",
                confidence=0.8,
                reasoning="quoted term",
            )

        # Question forms are best served by semantic / vector search
        if query_text.strip().endswith("?") or query_text.lower().startswith(
            ("what", "how", "why", "when", "where", "who")
        ):
            return RouteDecision(
                strategy="vector",
                confidence=0.7,
                reasoning="question form",
            )

        # Default to hybrid
        return RouteDecision(
            strategy="hybrid",
            confidence=0.5,
            reasoning="default",
        )
