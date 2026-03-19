"""Factory for creating a query embedder."""

from __future__ import annotations

from typing import TYPE_CHECKING

from opiko.ingest.embeddings.base import BaseEmbedder
from opiko.ingest.embeddings.factory import get_embedder
from opiko.shared.config import OpiKoSettings

if TYPE_CHECKING:
    from opiko.shared.credentials import CredentialResolver


async def get_query_embedder(
    settings: OpiKoSettings,
    resolver: CredentialResolver | None = None,
) -> BaseEmbedder:
    """Create an embedder for query embedding.

    Uses retrieve-specific provider/model if configured,
    otherwise falls back to ingest embedding settings.
    """
    if settings.retrieve_embedding_provider and settings.retrieve_embedding_model:
        overridden = settings.model_copy(
            update={
                "embedding_provider": settings.retrieve_embedding_provider,
                "embedding_model": settings.retrieve_embedding_model,
            },
        )
        return await get_embedder(overridden, resolver=resolver)

    return await get_embedder(settings, resolver=resolver)
