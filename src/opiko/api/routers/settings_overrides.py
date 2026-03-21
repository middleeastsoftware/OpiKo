"""Settings override management endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from opiko.api.deps import ConnDep, SettingsResolverDep
from opiko.api.schemas import (
    SettingAuditEntry,
    SettingAuditResponse,
    SettingDeleteResponse,
    SettingImpactAnalysis,
    SettingOverrideInfo,
    SettingPreviewResponse,
    SettingsOverridesResponse,
    SettingWriteRequest,
    SettingWriteResponse,
)
from opiko.shared.db.pg_models import SettingCategory
from opiko.shared.impact_analyzer import SettingsImpactAnalyzer
from opiko.shared.repositories.pg_settings import PgSettingsOverrideRepo
from opiko.shared.settings_registry import (
    CAREFUL_WARNINGS,
    OVERRIDABLE_SETTINGS,
    SETTINGS_CATEGORIES,
    get_category,
    validate_setting_value,
)

router = APIRouter()


def _get_override_repo(conn: ConnDep) -> PgSettingsOverrideRepo:
    return PgSettingsOverrideRepo(conn.pg_session_factory)


# ---------------------------------------------------------------------------
# GET /settings/overrides — list all overridable settings
# ---------------------------------------------------------------------------


@router.get(
    "",
    response_model=SettingsOverridesResponse,
    summary="List all overridable settings",
    description=(
        "Return all 47 overridable settings with their resolved values, "
        "categories, and sources (database/environment/default)."
    ),
)
async def list_overrides(
    settings_resolver: SettingsResolverDep,
    conn: ConnDep,
) -> SettingsOverridesResponse:
    repo = _get_override_repo(conn)
    db_records = await repo.get_all()
    db_map = {r.key: r for r in db_records}

    items: list[SettingOverrideInfo] = []
    for key in sorted(OVERRIDABLE_SETTINGS):
        db_rec = db_map.get(key)
        items.append(
            SettingOverrideInfo(
                key=key,
                value=settings_resolver.get(key),
                category=SETTINGS_CATEGORIES[key].value,
                source=settings_resolver.get_source(key),
                updated_at=db_rec.updated_at if db_rec else None,
                updated_by=db_rec.updated_by if db_rec else None,
            )
        )

    return SettingsOverridesResponse(overrides=items)


# ---------------------------------------------------------------------------
# PUT /settings/overrides — write a setting override
# ---------------------------------------------------------------------------


@router.put(
    "",
    response_model=SettingWriteResponse | SettingPreviewResponse,
    summary="Write a setting override",
    description=(
        "Set a runtime override for an overridable setting. "
        "Safe settings are written directly. Careful settings include a warning. "
        "Protected settings require `confirm=true` or return a preview with "
        "impact analysis."
    ),
)
async def write_override(
    body: SettingWriteRequest,
    settings_resolver: SettingsResolverDep,
    conn: ConnDep,
) -> SettingWriteResponse | SettingPreviewResponse:
    # Validate key is overridable
    if body.key not in OVERRIDABLE_SETTINGS:
        raise HTTPException(
            status_code=400,
            detail=f"Setting {body.key!r} is not overridable.",
        )

    # Validate value type
    try:
        validated_value = validate_setting_value(body.key, body.value)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    category = get_category(body.key)
    warning = CAREFUL_WARNINGS.get(body.key)
    repo = _get_override_repo(conn)

    # Protected: require confirm or return preview
    if category == SettingCategory.protected and not body.confirm:
        analyzer = SettingsImpactAnalyzer(conn.pg_session_factory)
        impact_data = await analyzer.analyze(body.key, validated_value)
        return SettingPreviewResponse(
            key=body.key,
            current_value=settings_resolver.get(body.key),
            proposed_value=validated_value,
            category=category.value,
            warning=warning,
            impact=SettingImpactAnalysis(**impact_data),
        )

    # Impact analysis for protected (with confirm)
    impact = None
    if category == SettingCategory.protected:
        analyzer = SettingsImpactAnalyzer(conn.pg_session_factory)
        impact_data = await analyzer.analyze(body.key, validated_value)
        impact = SettingImpactAnalysis(**impact_data)

    # Write
    old_value, new_value = await repo.upsert(
        key=body.key,
        value=validated_value,
        category=category.value,
        updated_by=body.updated_by,
        reason=body.reason,
    )

    # Refresh cache
    settings_resolver.clear_cache()
    await settings_resolver.load_overrides()

    return SettingWriteResponse(
        key=body.key,
        old_value=old_value,
        new_value=new_value,
        category=category.value,
        warning=warning,
        impact=impact,
    )


# ---------------------------------------------------------------------------
# DELETE /settings/overrides/{key} — remove an override
# ---------------------------------------------------------------------------


@router.delete(
    "/{key}",
    response_model=SettingDeleteResponse,
    summary="Delete a setting override",
    description=(
        "Remove a runtime override, reverting the setting to its "
        "environment or default value."
    ),
)
async def delete_override(
    key: str,
    settings_resolver: SettingsResolverDep,
    conn: ConnDep,
) -> SettingDeleteResponse:
    if key not in OVERRIDABLE_SETTINGS:
        raise HTTPException(
            status_code=400,
            detail=f"Setting {key!r} is not overridable.",
        )

    repo = _get_override_repo(conn)
    deleted = await repo.delete(key)

    # Refresh cache
    settings_resolver.clear_cache()
    await settings_resolver.load_overrides()

    # The value after deletion is the env/default value
    reverted_to = getattr(settings_resolver.settings, key, None)

    return SettingDeleteResponse(
        key=key,
        deleted=deleted,
        reverted_to=reverted_to,
    )


# ---------------------------------------------------------------------------
# POST /settings/overrides/preview — impact analysis
# ---------------------------------------------------------------------------


@router.post(
    "/preview",
    response_model=SettingPreviewResponse,
    summary="Preview a setting change",
    description="Run impact analysis for any setting change without writing.",
)
async def preview_override(
    body: SettingWriteRequest,
    settings_resolver: SettingsResolverDep,
    conn: ConnDep,
) -> SettingPreviewResponse:
    if body.key not in OVERRIDABLE_SETTINGS:
        raise HTTPException(
            status_code=400,
            detail=f"Setting {body.key!r} is not overridable.",
        )

    try:
        validated_value = validate_setting_value(body.key, body.value)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    category = get_category(body.key)
    warning = CAREFUL_WARNINGS.get(body.key)

    analyzer = SettingsImpactAnalyzer(conn.pg_session_factory)
    impact_data = await analyzer.analyze(body.key, validated_value)

    return SettingPreviewResponse(
        key=body.key,
        current_value=settings_resolver.get(body.key),
        proposed_value=validated_value,
        category=category.value,
        warning=warning,
        impact=SettingImpactAnalysis(**impact_data),
    )


# ---------------------------------------------------------------------------
# GET /settings/overrides/audit — audit log
# ---------------------------------------------------------------------------


@router.get(
    "/audit",
    response_model=SettingAuditResponse,
    summary="View settings audit log",
    description="Paginated audit trail of all settings override changes.",
)
async def get_audit_log(
    conn: ConnDep,
    key: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> SettingAuditResponse:
    repo = _get_override_repo(conn)
    entries = await repo.get_audit_log(key=key, limit=limit, offset=offset)

    return SettingAuditResponse(
        entries=[SettingAuditEntry(**e) for e in entries],
        total=len(entries),
    )
