"""FastMCP server instance with tri-store lifespan management."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from fastmcp import FastMCP
from fastmcp.server.lifespan import Lifespan

from opiko.ingest.db.connections import ConnectionManager
from opiko.ingest.repositories.pg_credential import PgCredentialRepo
from opiko.shared.config import OpiKoSettings
from opiko.shared.credentials import CredentialResolver


async def _app_lifespan(
    server: FastMCP[Any],
) -> AsyncIterator[dict[str, Any] | None]:
    """Initialize tri-store connections, build services, yield context."""
    settings = OpiKoSettings()
    conn = ConnectionManager(settings)
    await conn.initialize()

    # Settings resolver (DB-backed overrides)
    settings_resolver = None
    try:
        from opiko.shared.repositories.pg_settings import PgSettingsOverrideRepo
        from opiko.shared.settings_resolver import SettingsResolver

        override_repo = PgSettingsOverrideRepo(conn.pg_session_factory)
        settings_resolver = SettingsResolver(settings, override_repo)
        await settings_resolver.load_overrides()
    except Exception:
        # If settings tables don't exist yet, fall back to plain settings
        pass

    # Credential resolver
    cred_repo = None
    if settings.credential_encryption_key:
        cred_repo = PgCredentialRepo(
            conn.pg_session_factory, settings.credential_encryption_key
        )
    resolver = CredentialResolver(settings, cred_repo)

    try:
        yield {
            "conn": conn,
            "settings": settings,
            "settings_resolver": settings_resolver,
            "resolver": resolver,
            "cred_repo": cred_repo,
        }
    finally:
        await conn.close()


mcp = FastMCP(
    name="OpiKo",
    instructions=(
        "OpiKo is an intelligent knowledge retrieval platform. "
        "Use the search tool to find information in ingested documents. "
        "Use the ingest tool to add new documents. "
        "Use health to check system status."
    ),
    lifespan=Lifespan(_app_lifespan),
)
