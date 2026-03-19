"""Provider credential validation via minimal test API calls."""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING, ClassVar

from opiko.api.schemas import CredentialValidateResponse

if TYPE_CHECKING:
    from opiko.shared.credentials import CredentialResolver


class ProviderValidator:
    """Validates provider credentials with lightweight test calls."""

    _SUPPORTED: ClassVar[set[str]] = {"openai", "cohere", "local", "anthropic"}

    async def validate(
        self,
        provider: str,
        api_key: str | None,
        resolver: CredentialResolver,
    ) -> CredentialValidateResponse:
        """Dispatch to per-provider validation method.

        If *api_key* is provided explicitly it takes precedence;
        otherwise the resolver is used to look up the key.
        """
        if provider not in self._SUPPORTED:
            return CredentialValidateResponse(
                success=False,
                provider=provider,
                model="unknown",
                latency_ms=0.0,
                error=f"Unsupported provider: {provider}",
            )
        handler = getattr(self, f"_validate_{provider}")
        return await handler(api_key, resolver)

    async def _validate_openai(
        self,
        api_key: str | None,
        resolver: CredentialResolver,
    ) -> CredentialValidateResponse:
        key = api_key or await resolver.resolve_optional("openai")
        model = resolver.settings.embedding_model
        if not key:
            return CredentialValidateResponse(
                success=False,
                provider="openai",
                model=model,
                latency_ms=0.0,
                error="No API key available (DB or env).",
            )
        try:
            from openai import AsyncOpenAI

            client = AsyncOpenAI(api_key=key)
            start = time.perf_counter()
            await client.embeddings.create(
                input=["test"],
                model=model,
                dimensions=resolver.settings.embedding_dimensions,
            )
            latency = (time.perf_counter() - start) * 1000
            return CredentialValidateResponse(
                success=True,
                provider="openai",
                model=model,
                latency_ms=round(latency, 2),
            )
        except Exception as exc:
            return CredentialValidateResponse(
                success=False,
                provider="openai",
                model=model,
                latency_ms=0.0,
                error=str(exc),
            )

    async def _validate_cohere(
        self,
        api_key: str | None,
        resolver: CredentialResolver,
    ) -> CredentialValidateResponse:
        key = api_key or await resolver.resolve_optional("cohere")
        model = resolver.settings.embedding_model
        if not key:
            return CredentialValidateResponse(
                success=False,
                provider="cohere",
                model=model,
                latency_ms=0.0,
                error="No API key available (DB or env).",
            )
        try:
            from cohere import AsyncClientV2

            client = AsyncClientV2(api_key=key)
            start = time.perf_counter()
            await client.embed(
                texts=["test"],
                model=model,
                input_type="search_query",
                embedding_types=["float"],
            )
            latency = (time.perf_counter() - start) * 1000
            return CredentialValidateResponse(
                success=True,
                provider="cohere",
                model=model,
                latency_ms=round(latency, 2),
            )
        except Exception as exc:
            return CredentialValidateResponse(
                success=False,
                provider="cohere",
                model=model,
                latency_ms=0.0,
                error=str(exc),
            )

    async def _validate_local(
        self,
        api_key: str | None,
        resolver: CredentialResolver,
    ) -> CredentialValidateResponse:
        model = resolver.settings.embedding_model
        try:
            from sentence_transformers import SentenceTransformer

            start = time.perf_counter()
            st = await asyncio.to_thread(SentenceTransformer, model)
            await asyncio.to_thread(st.encode, ["test"])
            latency = (time.perf_counter() - start) * 1000
            return CredentialValidateResponse(
                success=True,
                provider="local",
                model=model,
                latency_ms=round(latency, 2),
            )
        except Exception as exc:
            return CredentialValidateResponse(
                success=False,
                provider="local",
                model=model,
                latency_ms=0.0,
                error=str(exc),
            )

    async def _validate_anthropic(
        self,
        api_key: str | None,
        resolver: CredentialResolver,
    ) -> CredentialValidateResponse:
        key = api_key or await resolver.resolve_optional("anthropic")
        model = resolver.settings.enrichment_summary_model
        if not key:
            return CredentialValidateResponse(
                success=False,
                provider="anthropic",
                model=model,
                latency_ms=0.0,
                error="No API key available (DB or env).",
            )
        try:
            from anthropic import AsyncAnthropic

            client = AsyncAnthropic(api_key=key)
            start = time.perf_counter()
            await client.messages.create(
                model=model,
                max_tokens=10,
                messages=[{"role": "user", "content": "ping"}],
            )
            latency = (time.perf_counter() - start) * 1000
            return CredentialValidateResponse(
                success=True,
                provider="anthropic",
                model=model,
                latency_ms=round(latency, 2),
            )
        except Exception as exc:
            return CredentialValidateResponse(
                success=False,
                provider="anthropic",
                model=model,
                latency_ms=0.0,
                error=str(exc),
            )
