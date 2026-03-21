"""Factory for creating vector store backends."""

from __future__ import annotations

from typing import Any

from opiko.ingest.repositories.vector_store import BaseVectorStore


def create_vector_store(provider: str, **kwargs: Any) -> BaseVectorStore:
    """Instantiate a vector store backend by provider name.

    Args:
        provider: One of ``"qdrant"``, ``"pinecone"``, ``"pgvector"``,
            ``"weaviate"``, or ``"chroma"``.
        **kwargs: Provider-specific configuration passed to the constructor.

    Returns:
        A configured ``BaseVectorStore`` implementation.

    Raises:
        ValueError: If *provider* is not recognised.
    """
    if provider == "qdrant":
        from qdrant_client import AsyncQdrantClient

        from opiko.ingest.repositories.vector_store import QdrantVectorStore

        client = AsyncQdrantClient(
            host=kwargs.get("host", "localhost"),
            port=kwargs.get("port", 6333),
        )
        return QdrantVectorStore(client)

    if provider == "pinecone":
        from opiko.ingest.repositories.pinecone_store import (
            PineconeVectorStore,
        )

        return PineconeVectorStore(
            api_key=kwargs["api_key"],
            environment=kwargs.get("environment", "us-east-1"),
        )

    if provider == "pgvector":
        from opiko.ingest.repositories.pgvector_store import PgVectorStore

        return PgVectorStore(dsn=kwargs["connection_string"])

    if provider == "weaviate":
        from opiko.ingest.repositories.weaviate_store import (
            WeaviateVectorStore,
        )

        return WeaviateVectorStore(
            url=kwargs.get("url", "http://localhost:8080"),
            api_key=kwargs.get("api_key"),
        )

    if provider == "chroma":
        from opiko.ingest.repositories.chroma_store import ChromaVectorStore

        return ChromaVectorStore(
            url=kwargs.get("url", "http://localhost:8000"),
            persist_directory=kwargs.get("persist_directory"),
        )

    raise ValueError(f"Unknown vector store provider: {provider}")
