"""Abstract base class for rerankers."""

from __future__ import annotations

import abc

from opiko.retrieve.models import EnrichedResult


class BaseReranker(abc.ABC):
    """Abstract interface for chunk reranking.

    Contract: output list length must equal input list length.
    All chunks are scored, even if score is 0.0.
    """

    @abc.abstractmethod
    async def rerank(
        self,
        query: str,
        chunks: list[EnrichedResult],
    ) -> list[tuple[EnrichedResult, float]]:
        """Rerank chunks, return (chunk, rerank_score) pairs sorted by score desc."""
        ...
