"""Factory for creating reranker instances."""

from __future__ import annotations

from opiko.refine.rerankers.base import BaseReranker
from opiko.shared.config import OpiKoSettings


def get_reranker(
    provider: str, settings: OpiKoSettings, **kwargs: object,
) -> BaseReranker:
    """Create a reranker for the given provider.

    Args:
        provider: One of 'cohere', 'cross_encoder', 'llm'.
        settings: Application settings (API keys, model names).
        **kwargs: Additional provider-specific overrides.

    Returns:
        A configured BaseReranker instance.

    Raises:
        ValueError: If the provider is not supported.
    """
    if provider == "cohere":
        from opiko.refine.rerankers.cohere import CohereReranker

        api_key = str(
            kwargs.get("api_key") or settings.cohere_api_key or ""
        )
        model = str(
            kwargs.get("model")
            or settings.refine_rerank_model
            or "rerank-v3.5"
        )
        return CohereReranker(api_key=api_key, model=model)

    if provider == "cross_encoder":
        from opiko.refine.rerankers.cross_encoder import CrossEncoderReranker

        model_name = str(
            kwargs.get("model")
            or settings.refine_rerank_model
            or "cross-encoder/ms-marco-MiniLM-L-6-v2"
        )
        return CrossEncoderReranker(model_name=model_name)

    if provider == "llm":
        from opiko.refine.rerankers.llm import LLMReranker

        llm_provider = str(
            kwargs.get("llm_provider")
            or settings.enrichment_summary_provider
        )
        api_key = str(
            kwargs.get("api_key")
            or settings.openai_api_key
            or settings.anthropic_api_key
            or ""
        )
        raw_model = (
            kwargs.get("model") or settings.refine_rerank_model
        )
        llm_model = str(raw_model) if raw_model else None
        return LLMReranker(
            provider=llm_provider,
            api_key=api_key,
            model=llm_model,
        )

    supported = ["cohere", "cross_encoder", "llm"]
    msg = f"Unsupported reranker provider: {provider!r}. Supported: {supported}"
    raise ValueError(msg)
