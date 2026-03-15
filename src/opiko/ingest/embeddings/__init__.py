"""Embedding providers for text vectorization."""

from opiko.ingest.embeddings.base import BaseEmbedder
from opiko.ingest.embeddings.factory import get_embedder

__all__ = [
    "BaseEmbedder",
    "get_embedder",
]
