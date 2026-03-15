"""Local embedding provider using sentence-transformers."""

from __future__ import annotations

import asyncio
from typing import Any

from opiko.ingest.embeddings.base import BaseEmbedder
from opiko.shared.exceptions import EmbedderError


class LocalEmbedder(BaseEmbedder):
    """Embedder using a local sentence-transformers model."""

    def __init__(
        self,
        model: str = "all-MiniLM-L6-v2",
        dims: int = 384,
    ) -> None:
        try:
            from sentence_transformers import (
                SentenceTransformer,
            )
        except ImportError as exc:
            msg = (
                "Install local embedding support: "
                "uv add sentence-transformers"
            )
            raise ImportError(msg) from exc

        self._st: Any = SentenceTransformer(model)
        self._model = model
        self._dims = dims

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def dimensions(self) -> int:
        return self._dims

    async def embed(
        self, texts: list[str],
    ) -> list[list[float]]:
        try:
            embeddings = await asyncio.to_thread(
                self._st.encode, texts,
            )
            return [list(map(float, vec)) for vec in embeddings]
        except EmbedderError:
            raise
        except Exception as exc:
            raise EmbedderError(f"Local embedding failed: {exc}") from exc
