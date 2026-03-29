"""Quantized vector store wrapper using TurboQuant."""

from __future__ import annotations

import uuid
from typing import Any

import numpy as np
from loguru import logger

from opiko.ingest.models import EmbeddedChunk
from opiko.ingest.repositories.vector_store import BaseVectorStore
from opiko.quantize.registry import get_encoder


class QuantizedVectorStoreWrapper(BaseVectorStore):
    """Wraps a BaseVectorStore, quantizing vectors before storage.

    Uses the decorator pattern: all BaseVectorStore methods are delegated
    to the inner store. On upsert, embeddings go through TurboQuant
    encode → decode (lossy round-trip) before being passed to the inner
    store. Search queries are passed through unchanged.
    """

    def __init__(
        self,
        inner: BaseVectorStore,
        dimension: int,
        bits: int = 4,
        seed: int = 42,
    ) -> None:
        self._inner = inner
        self._encoder = get_encoder(dimension, bits, seed)
        logger.info(
            "TurboQuant enabled: {bits}-bit, dim={dim}",
            bits=bits,
            dim=dimension,
        )

    async def upsert(self, chunks: list[EmbeddedChunk], collection_name: str) -> None:
        """Quantize embeddings then delegate upsert to inner store."""
        if not chunks:
            return await self._inner.upsert(chunks, collection_name)

        embeddings = np.array([c.embedding for c in chunks], dtype=np.float32)

        # Preserve original norms; quantization operates on unit vectors
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1.0, norms)
        normalized = embeddings / norms

        # Lossy round-trip: batch encode → decode, no QuantizedVector objects
        codes, signs, norms_q = self._encoder.encode_batch(normalized)
        dequantized = self._encoder.decode_batch(codes, signs, norms_q)

        # Restore original magnitudes
        dequantized = dequantized * norms

        quantized_chunks = [
            c.model_copy(update={"embedding": dequantized[i].tolist()})
            for i, c in enumerate(chunks)
        ]
        await self._inner.upsert(quantized_chunks, collection_name)

    async def search(
        self,
        vector: list[float],
        collection_name: str,
        top_k: int = 10,
        filters: dict[str, Any] | None = None,
        score_threshold: float | None = None,
    ) -> list[dict[str, Any]]:
        """Pass search through to inner store unchanged."""
        return await self._inner.search(
            vector, collection_name, top_k, filters, score_threshold
        )

    async def delete_by_ids(self, ids: list[uuid.UUID], collection_name: str) -> None:
        """Delegate to inner store."""
        return await self._inner.delete_by_ids(ids, collection_name)

    async def delete_collection(self, name: str) -> None:
        """Delegate to inner store."""
        return await self._inner.delete_collection(name)

    async def create_collection(self, name: str, dimension: int) -> None:
        """Delegate to inner store."""
        return await self._inner.create_collection(name, dimension)

    async def collection_exists(self, name: str) -> bool:
        """Delegate to inner store."""
        return await self._inner.collection_exists(name)
