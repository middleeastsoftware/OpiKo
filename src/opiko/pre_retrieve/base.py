"""Abstract base class for query transformers."""

from __future__ import annotations

import abc

from opiko.pre_retrieve.models import TransformedQuery


class BaseQueryTransformer(abc.ABC):
    """Interface for pre-retrieval query transformation strategies."""

    @abc.abstractmethod
    async def transform(self, query_text: str) -> list[TransformedQuery]:
        """Transform a query into one or more search-optimised variants."""
        ...
