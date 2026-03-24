"""Factory for creating query transformers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from opiko.pre_retrieve.base import BaseQueryTransformer
from opiko.shared.config import OpiKoSettings

if TYPE_CHECKING:
    from opiko.shared.credentials import CredentialResolver


async def get_query_transformer(
    strategy: str,
    settings: OpiKoSettings,
    resolver: CredentialResolver | None = None,
    context_turns: list | None = None,
) -> BaseQueryTransformer:
    """Create a query transformer for the given strategy.

    Lazily imports concrete implementations so the module stays lightweight
    when only one strategy is used.
    """
    from opiko.generate import get_llm_client

    client = await get_llm_client(
        settings.pre_retrieve_model, settings, resolver=resolver
    )

    if strategy == "rewrite":
        from opiko.pre_retrieve.rewriter import QueryRewriter

        return QueryRewriter(client)

    if strategy == "hyde":
        from opiko.pre_retrieve.hyde import HyDETransformer

        return HyDETransformer(client)

    if strategy == "multi_query":
        from opiko.pre_retrieve.multi_query import MultiQueryTransformer

        return MultiQueryTransformer(
            client, max_queries=settings.pre_retrieve_max_queries
        )

    if strategy == "contextual_rewrite":
        from opiko.pre_retrieve.contextual_rewriter import ContextualRewriter

        return ContextualRewriter(client, context_turns or [])

    msg = f"Unknown pre-retrieve strategy: {strategy}"
    raise ValueError(msg)
