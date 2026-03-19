"""Read-only settings visibility and provider status endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from opiko.api.deps import ConnDep, SettingsDep
from opiko.api.schemas import (
    ProviderStatus,
    ProviderStatusResponse,
    SettingsResponse,
)
from opiko.ingest.repositories.pg_credential import PgCredentialRepo
from opiko.shared.config import OpiKoSettings
from opiko.shared.credentials import PROVIDER_ENV_REGISTRY

router = APIRouter()

# ---------------------------------------------------------------------------
# Masking
# ---------------------------------------------------------------------------

_SECRET_PATTERNS = {"password", "api_key", "secret", "encryption_key", "token"}


def _mask_settings(settings: OpiKoSettings) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for field_name in OpiKoSettings.model_fields:
        value = getattr(settings, field_name)
        if any(p in field_name for p in _SECRET_PATTERNS):
            result[field_name] = "********" if value else None
        else:
            result[field_name] = value
    return result


# ---------------------------------------------------------------------------
# Provider presentation metadata (kept here — it's a view concern)
# ---------------------------------------------------------------------------

_PROVIDER_META: dict[str, dict[str, Any]] = {
    "openai": {
        "type": "both",
        "config_fields": ["embedding_provider", "enrichment_summary_provider"],
    },
    "cohere": {
        "type": "embedding",
        "config_fields": ["embedding_provider"],
    },
    "local": {
        "type": "embedding",
        "config_fields": ["embedding_provider"],
    },
    "anthropic": {
        "type": "enrichment",
        "config_fields": ["enrichment_summary_provider"],
    },
}

# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get(
    "",
    response_model=SettingsResponse,
    summary="View application settings",
    description="Return all configuration fields with secrets masked as `********`.",
)
async def get_settings(settings: SettingsDep) -> SettingsResponse:
    return SettingsResponse(settings=_mask_settings(settings))


@router.get(
    "/providers",
    response_model=ProviderStatusResponse,
    summary="Provider status overview",
    description=(
        "Return each known provider's credential availability "
        "and which config fields reference it."
    ),
)
async def get_provider_status(
    conn: ConnDep,
    settings: SettingsDep,
) -> ProviderStatusResponse:
    db_providers: set[str] = set()
    if settings.credential_encryption_key:
        repo = PgCredentialRepo(
            conn.pg_session_factory, settings.credential_encryption_key
        )
        rows = await repo.list_credentials()
        db_providers = {r["provider"] for r in rows if r["is_active"]}

    statuses: list[ProviderStatus] = []
    for name, env_field in PROVIDER_ENV_REGISTRY.items():
        meta = _PROVIDER_META.get(name, {"type": "unknown", "config_fields": []})
        has_env = bool(getattr(settings, env_field, None)) if env_field else False
        configured_as = [
            f for f in meta["config_fields"] if getattr(settings, f, None) == name
        ]
        statuses.append(
            ProviderStatus(
                provider=name,
                type=meta["type"],
                has_env_key=has_env,
                has_db_credential=name in db_providers,
                configured_as=configured_as,
            )
        )

    return ProviderStatusResponse(providers=statuses)
