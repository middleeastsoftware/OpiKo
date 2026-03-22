"""Cohere embedding provider."""

from __future__ import annotations

from cohere import AsyncClientV2

from opiko.ingest.embeddings.base import BaseEmbedder
from opiko.shared.exceptions import EmbedderError


class CohereEmbedder(BaseEmbedder):
    """Embedder using Cohere's embedding API."""

    def __init__(
        self,
        api_key: str,
        model: str = "embed-english-v3.0",
        dims: int = 1024,
    ) -> None:
        self._client = AsyncClientV2(api_key=api_key)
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
            resp = await self._client.embed(
                texts=texts,
                model=self._model,
                input_type="search_document",
                embedding_types=["float"],
            )
            return [
                list(e)
                for e in resp.embeddings.float_  # type: ignore[union-attr]
            ]
        except EmbedderError:
            raise
        except Exception as exc:
            raise EmbedderError(f"Cohere embedding failed: {exc}") from exc
