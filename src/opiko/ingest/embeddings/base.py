"""Abstract base class for embedding providers."""

from __future__ import annotations

import abc


class BaseEmbedder(abc.ABC):
    """Abstract interface for text embedding."""

    @abc.abstractmethod
    async def embed(
        self,
        texts: list[str],
    ) -> list[list[float]]:
        """Embed a batch of texts into vector representations.

        Args:
            texts: List of text strings to embed.

        Returns:
            List of embedding vectors, one per input text.

        Raises:
            EmbedderError: If the embedding API call fails.
        """
        ...

    @property
    @abc.abstractmethod
    def model_name(self) -> str:
        """The name of the embedding model."""
        ...

    @property
    @abc.abstractmethod
    def dimensions(self) -> int:
        """The dimensionality of the embedding vectors."""
        ...
