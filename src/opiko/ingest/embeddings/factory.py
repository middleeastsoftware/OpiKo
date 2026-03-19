"""Factory for creating embedding providers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from opiko.ingest.embeddings.base import BaseEmbedder
from opiko.shared.config import OpiKoSettings
from opiko.shared.exceptions import CredentialError, EmbedderError

if TYPE_CHECKING:
    from opiko.shared.credentials import CredentialResolver


async def get_embedder(
    settings: OpiKoSettings,
    resolver: CredentialResolver | None = None,
) -> BaseEmbedder:
    """Create an embedder based on settings.

    Key resolution is delegated to the ``CredentialResolver``
    (DB → env → error).  When no resolver is provided, an env-only
    instance is created automatically.
    """
    if resolver is None:
        from opiko.shared.credentials import CredentialResolver as _CR

        resolver = _CR(settings)

    provider = settings.embedding_provider
    cred_name = settings.embedding_credential_name

    if provider == "openai":
        try:
            cred = await resolver.resolve_full("openai", name=cred_name)
        except CredentialError as exc:
            raise EmbedderError(str(exc)) from exc

        from opiko.ingest.embeddings.openai import (
            OpenAIEmbedder,
        )

        return OpenAIEmbedder(
            api_key=cred.api_key,
            model=settings.embedding_model,
            dims=settings.embedding_dimensions,
            base_url=cred.base_url,
        )

    if provider == "cohere":
        try:
            cred = await resolver.resolve_full("cohere", name=cred_name)
        except CredentialError as exc:
            raise EmbedderError(str(exc)) from exc

        from opiko.ingest.embeddings.cohere import (
            CohereEmbedder,
        )

        return CohereEmbedder(
            api_key=cred.api_key,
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
