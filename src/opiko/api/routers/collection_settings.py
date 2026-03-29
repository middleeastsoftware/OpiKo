"""Per-collection settings management endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from opiko.api.deps import ConnDep, SettingsResolverDep
from opiko.api.schemas import (
    CollectionSettingDeleteResponse,
    CollectionSettingsBatchWrite,
    CollectionSettingsBatchWriteResponse,
    CollectionSettingsResponse,
    CollectionSettingWrite,
    CollectionSettingWriteResponse,
)
from opiko.shared.repositories.pg_collection_settings import (
    PgCollectionSettingsRepo,
)
from opiko.shared.settings_registry import (
    OVERRIDABLE_SETTINGS,
    validate_setting_value,
)

router = APIRouter()

_EFFECTIVE_KEYS = (
    "embedding_provider",
    "embedding_model",
    "embedding_dimensions",
    "chunking_strategy",
    "chunk_size",
    "chunk_overlap",
    "retrieve_top_k",
    "retrieve_score_threshold",
    "retrieve_collection",
    "retrieve_embedding_provider",
    "retrieve_embedding_model",
    "refine_filter_enabled",
    "refine_dedup_semantic_threshold",
    "refine_min_chunk_length",
    "refine_rerank_enabled",
    "refine_rerank_provider",
    "refine_rerank_model",
    "refine_top_n",
    "refine_rerank_threshold",
    "refine_compress_enabled",
    "refine_compress_provider",
    "refine_compress_model",
    "enrichment_summary_provider",
    "enrichment_summary_model",
    "enrichment_entities_provider",
    "enrichment_keywords_provider",
    "embedding_credential_name",
    "enrichment_credential_name",
    "llm_credential_name",
    "rerank_credential_name",
    "evaluate_judge_model",
    "evaluate_faithfulness_threshold",
    "evaluate_answer_relevancy_threshold",
    "evaluate_context_precision_threshold",
    "evaluate_context_recall_threshold",
    "evaluate_hallucination_threshold",
    "evaluate_citation_accuracy_threshold",
    "evaluate_overall_threshold",
    "evaluate_auto_retry",
    "evaluate_auto",
    "evaluate_auto_poll_interval",
    "evaluate_auto_sample_rate",
    "evaluate_metric_weights",
    "max_upload_size_mb",
    "api_request_timeout",
    "health_check_timeout",
    "default_collection",
    "graph_enricher_enabled",
    "graph_enricher_default_mode",
    "graph_enricher_gliner_threshold",
)


def _get_repo(conn: ConnDep) -> PgCollectionSettingsRepo:
    return PgCollectionSettingsRepo(conn.pg_session_factory)


# ---------------------------------------------------------------------------
# GET /collections/{name}/settings
# ---------------------------------------------------------------------------


@router.get(
    "/{collection_name}/settings",
    response_model=CollectionSettingsResponse,
    summary="Get collection settings",
    description=(
        "Return settings for a collection, including both the collection-level "
        "overrides and the effective settings (merged with global)."
    ),
)
async def get_collection_settings(
    collection_name: str,
    conn: ConnDep,
    settings_resolver: SettingsResolverDep,
) -> CollectionSettingsResponse:
    repo = _get_repo(conn)
    overrides = await repo.get_all(collection_name)

    # Build effective settings: global resolved values + collection overrides
    effective: dict[str, object] = {}
    for key in _EFFECTIVE_KEYS:
        effective[key] = settings_resolver.get(key)
    effective.update(overrides)

    return CollectionSettingsResponse(
        collection=collection_name,
        settings=overrides,
        effective=effective,
    )


# ---------------------------------------------------------------------------
# PUT /collections/{name}/settings
# ---------------------------------------------------------------------------


@router.put(
    "/{collection_name}/settings",
    response_model=CollectionSettingWriteResponse,
    summary="Set a collection setting",
    description="Set a single setting override for a collection.",
)
async def set_collection_setting(
    collection_name: str,
    body: CollectionSettingWrite,
    conn: ConnDep,
) -> CollectionSettingWriteResponse:
    if body.key not in OVERRIDABLE_SETTINGS:
        raise HTTPException(
            status_code=400,
            detail=f"Setting {body.key!r} is not overridable.",
        )

    try:
        validated = validate_setting_value(body.key, body.value)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    repo = _get_repo(conn)
    await repo.set(collection_name, body.key, validated)

    return CollectionSettingWriteResponse(
        collection=collection_name,
        key=body.key,
        value=validated,
    )


# ---------------------------------------------------------------------------
# PUT /collections/{name}/settings/batch
# ---------------------------------------------------------------------------


@router.put(
    "/{collection_name}/settings/batch",
    response_model=CollectionSettingsBatchWriteResponse,
    summary="Set multiple collection settings",
    description="Set multiple setting overrides for a collection at once.",
)
async def set_collection_settings_batch(
    collection_name: str,
    body: CollectionSettingsBatchWrite,
    conn: ConnDep,
) -> CollectionSettingsBatchWriteResponse:
    validated: dict[str, object] = {}
    for key, value in body.settings.items():
        if key not in OVERRIDABLE_SETTINGS:
            raise HTTPException(
                status_code=400,
                detail=f"Setting {key!r} is not overridable.",
            )
        try:
            validated[key] = validate_setting_value(key, value)
        except (ValueError, KeyError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    repo = _get_repo(conn)
    await repo.set_many(collection_name, validated)

    return CollectionSettingsBatchWriteResponse(
        collection=collection_name,
        settings=validated,
    )


# ---------------------------------------------------------------------------
# DELETE /collections/{name}/settings/{key}
# ---------------------------------------------------------------------------


@router.delete(
    "/{collection_name}/settings/{key}",
    response_model=CollectionSettingDeleteResponse,
    summary="Delete a collection setting",
    description=(
        "Remove a collection setting override. The setting reverts to the global value."
    ),
)
async def delete_collection_setting(
    collection_name: str,
    key: str,
    conn: ConnDep,
) -> CollectionSettingDeleteResponse:
    repo = _get_repo(conn)
    deleted = await repo.delete(collection_name, key)
    if not deleted:
        raise HTTPException(status_code=404, detail="Setting not found.")
    return CollectionSettingDeleteResponse(
        message="Setting removed",
        key=key,
    )
