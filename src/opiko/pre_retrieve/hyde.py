"""Hypothetical Document Embedding (HyDE) transformer."""

from __future__ import annotations

from opiko.generate import BaseLLMClient
from opiko.pre_retrieve.base import BaseQueryTransformer
from opiko.pre_retrieve.models import TransformedQuery


class HyDETransformer(BaseQueryTransformer):
    """Generates a hypothetical answer passage for embedding-based retrieval.

    Instead of embedding the raw question, HyDE generates a short passage
    that *would* answer the question, then uses that passage as the search
    query.  This often yields better cosine-similarity matches because the
    hypothetical document lives in the same semantic space as the stored
    chunks.
    """

    def __init__(self, client: BaseLLMClient) -> None:
        self._client = client

    async def transform(self, query_text: str) -> list[TransformedQuery]:
        prompt = (
            "Write a short passage (2-3 sentences) that would be a good answer "
            "to this question. Write only the passage, nothing else.\n\n"
            f"Question: {query_text}"
        )
        hypothetical = await self._client.complete(prompt)
        return [
            TransformedQuery(
                original_text=query_text,
                transformed_text=hypothetical.strip(),
                strategy="hyde",
            )
        ]
