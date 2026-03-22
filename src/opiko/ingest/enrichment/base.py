"""Abstract base class for enrichment providers."""

from __future__ import annotations

import abc

from opiko.ingest.models import Chunk, EnrichmentResult


class BaseEnricher(abc.ABC):
    """Abstract interface for chunk enrichment."""

    @abc.abstractmethod
    async def enrich(
        self,
        chunks: list[Chunk],
    ) -> list[EnrichmentResult]:
        """Enrich a batch of chunks.

        Args:
            chunks: List of chunks to enrich.

        Returns:
            List of enrichment results, one per input chunk.

        Raises:
            EnricherError: If the enrichment call fails.
        """
        ...

    @property
    @abc.abstractmethod
    def enrichment_type(self) -> str:
        """The type of enrichment: 'summary', 'entities', or 'keywords'."""
        ...
