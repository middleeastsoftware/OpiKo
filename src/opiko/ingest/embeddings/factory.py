"""Factory for creating embedding providers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from opiko.ingest.embeddings.base import BaseEmbedder
from opiko.shared.config import OpiKoSettings
from opiko.shared.exceptions import EmbedderError

if TYPE_CHECKING:
    from opiko.ingest.repositories.pg_credential import (
        PgCredentialRepo,
    )


async def get_embedder(
    settings: OpiKoSettings,
    credential_repo: PgCredentialRepo | None = None,
) -> BaseEmbedder:
    """Create an embedder based on settings.

    Key resolution order:
    1. Environment variable (settings.openai_api_key etc.)
    2. Credential repo (DB-stored encrypted key)
    3. EmbedderError if neither available
    """
    provider = settings.embedding_provider

    if provider == "openai":
        key = settings.openai_api_key
        if not key and credential_repo is not None:
            key = await credential_repo.get_value("openai")
        if not key:
            msg = (
                "OpenAI API key required. Set "
                "OPIKO_OPENAI_API_KEY or store via "
                "credential repo."
            )
            raise EmbedderError(msg)

        from opiko.ingest.embeddings.openai import (
            OpenAIEmbedder,
        )

        return OpenAIEmbedder(
            api_key=key,
            model=settings.embedding_model,
            dims=settings.embedding_dimensions,
        )

    if provider == "cohere":
        key = settings.cohere_api_key
        if not key and credential_repo is not None:
            key = await credential_repo.get_value("cohere")
        if not key:
            msg = (
                "Cohere API key required. Set "
                "OPIKO_COHERE_API_KEY or store via "
                "credential repo."
            )
            raise EmbedderError(msg)

        from opiko.ingest.embeddings.cohere import (
            CohereEmbedder,
        )

        return CohereEmbedder(
            api_key=key,
            model=settings.embedding_model,
            dims=settings.embedding_dimensions,
        )

    if provider == "local":
        from opiko.ingest.embeddings.local import (
            LocalEmbedder,
        )

        return LocalEmbedder(
            model=settings.embedding_model,
            dims=settings.embedding_dimensions,
        )

    msg = f"Unknown embedding provider: {provider!r}"
    raise EmbedderError(msg)
