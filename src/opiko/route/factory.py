"""Factory for building query routers."""

from __future__ import annotations

from opiko.route.base import BaseRouter
from opiko.shared.config import OpiKoSettings
from opiko.shared.credentials import CredentialResolver


async def get_router(
    settings: OpiKoSettings,
    resolver: CredentialResolver | None = None,
) -> BaseRouter:
    """Build a router based on the configured provider.

    Returns a :class:`RuleRouter` by default, or an :class:`LLMRouter` when
    ``settings.route_provider`` is ``"llm"``.
    """
    if settings.route_provider == "llm":
        from opiko.generate import get_llm_client
        from opiko.route.llm_router import LLMRouter

        client = await get_llm_client(
            settings.route_model, settings, resolver=resolver
        )
        return LLMRouter(client)

    from opiko.route.rule_router import RuleRouter

    return RuleRouter()
