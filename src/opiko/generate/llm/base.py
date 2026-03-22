"""Abstract base class for LLM clients."""

from __future__ import annotations

import abc
from typing import Any


class BaseLLMClient(abc.ABC):
    """Unified interface for LLM completions.

    All implementations must clamp temperature and handle
    provider-specific quirks internally.
    """

    @abc.abstractmethod
    async def complete(self, prompt: str) -> str:
        """Single string prompt, returns string response."""
        ...

    @abc.abstractmethod
    async def complete_json(self, prompt: str) -> dict[str, Any]:
        """Single string prompt, parses response as JSON.

        Raises ValueError with raw response if parsing fails.
        """
        ...

    @abc.abstractmethod
    async def complete_messages(
        self,
        messages: list[dict[str, str]],
    ) -> str:
        """Full message list (OpenAI-style), returns string response."""
        ...
