"""LLM-based context compression for the refine pipeline."""

from __future__ import annotations

from opiko.generate import BaseLLMClient


class LLMCompressor:
    """Extract query-relevant sentences from a passage using an LLM."""

    def __init__(self, client: BaseLLMClient) -> None:
        self._client = client

    async def compress(self, query: str, content: str) -> str:
        """Return only the sentences from *content* relevant to *query*."""
        prompt = (
            f'Given this query: "{query}"\n\n'
            f"Extract only the sentences from the following passage that are relevant "
            f"to answering the query. Return only the relevant text, nothing else.\n\n"
            f"Passage:\n{content}"
        )
        return await self._client.complete(prompt)
