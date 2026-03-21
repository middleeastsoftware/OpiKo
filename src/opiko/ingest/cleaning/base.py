"""Abstract base class for document cleaners."""

from __future__ import annotations

import abc


class BaseCleaner(abc.ABC):
    """Abstract interface for pre-processing document text before chunking."""

    @abc.abstractmethod
    async def clean(self, text: str) -> str:
        """Clean raw document text.

        Args:
            text: The raw document text to clean.

        Returns:
            Cleaned text ready for chunking.

        Raises:
            CleanerError: If the text cannot be cleaned.
        """
        ...
