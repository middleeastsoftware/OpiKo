"""OpenAI embedding provider."""

from __future__ import annotations

from openai import AsyncOpenAI

from opiko.ingest.embeddings.base import BaseEmbedder
from opiko.shared.exceptions import EmbedderError


class OpenAIEmbedder(BaseEmbedder):
    """Embedder using OpenAI's embedding API."""

    def __init__(
        self,
        api_key: str,
        model: str = "text-embedding-3-small",
        dims: int = 1536,
        base_url: str | None = None,
    ) -> None:
        self._client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        self._model = model
        self._dims = dims

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def dimensions(self) -> int:
        return self._dims

    async def embed(
        self,
        texts: list[str],
    ) -> list[list[float]]:
        try:
            resp = await self._client.embeddings.create(
                input=texts,
                model=self._model,
                dimensions=self._dims,
            )
            return [item.embedding for item in resp.data]
        except EmbedderError:
            raise
        except Exception as exc:
            raise EmbedderError(f"OpenAI embedding failed: {exc}") from exc
