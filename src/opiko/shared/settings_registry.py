"""Category registry and type validation for overridable settings."""

from __future__ import annotations

from typing import Any

from pydantic import TypeAdapter

from opiko.shared.config import OpiKoSettings
from opiko.shared.db.pg_models import SettingCategory

# ---------------------------------------------------------------------------
# Category mapping: setting key -> category
# ---------------------------------------------------------------------------

SETTINGS_CATEGORIES: dict[str, SettingCategory] = {
    # Safe — 36 total across this file (direct write, immediately effective);
    # the chunking/retrieve/refine and route/pre_retrieve groups below add more.
    "retrieve_top_k": SettingCategory.safe,
    "retrieve_score_threshold": SettingCategory.safe,
    "retrieve_collection": SettingCategory.safe,
    "default_collection": SettingCategory.safe,
    "evaluate_faithfulness_threshold": SettingCategory.safe,
    "evaluate_answer_relevancy_threshold": SettingCategory.safe,
    "evaluate_context_precision_threshold": SettingCategory.safe,
    "evaluate_context_recall_threshold": SettingCategory.safe,
    "evaluate_hallucination_threshold": SettingCategory.safe,
    "evaluate_citation_accuracy_threshold": SettingCategory.safe,
    "evaluate_overall_threshold": SettingCategory.safe,
    "evaluate_metric_weights": SettingCategory.safe,
    "evaluate_auto_retry": SettingCategory.safe,
    "refine_dedup_semantic_threshold": SettingCategory.safe,
    "refine_min_chunk_length": SettingCategory.safe,
    "refine_top_n": SettingCategory.safe,
    "refine_rerank_threshold": SettingCategory.safe,
    "max_upload_size_mb": SettingCategory.safe,
    "api_request_timeout": SettingCategory.safe,
    "health_check_timeout": SettingCategory.safe,
    # Careful — 21 total (write + warning + audit log); route_model and
    # pre_retrieve_model in the groups below are also careful.
    "evaluate_judge_model": SettingCategory.careful,
    "evaluate_auto": SettingCategory.careful,
    "evaluate_auto_poll_interval": SettingCategory.careful,
    "evaluate_auto_sample_rate": SettingCategory.careful,
    "enrichment_summary_provider": SettingCategory.careful,
    "enrichment_summary_model": SettingCategory.careful,
    "enrichment_entities_provider": SettingCategory.careful,
    "enrichment_keywords_provider": SettingCategory.careful,
    "refine_rerank_provider": SettingCategory.careful,
    "refine_rerank_model": SettingCategory.careful,
    "refine_compress_provider": SettingCategory.careful,
    "refine_compress_model": SettingCategory.careful,
    "refine_filter_enabled": SettingCategory.careful,
    "refine_rerank_enabled": SettingCategory.careful,
    "refine_compress_enabled": SettingCategory.careful,
    "embedding_credential_name": SettingCategory.careful,
    "enrichment_credential_name": SettingCategory.careful,
    "llm_credential_name": SettingCategory.careful,
    "rerank_credential_name": SettingCategory.careful,
    # Protected — 10 total (requires confirm, impact analysis); includes
    # refine_rerank_stages below.
    "embedding_provider": SettingCategory.protected,
    "embedding_model": SettingCategory.protected,
    "embedding_dimensions": SettingCategory.protected,
    "retrieve_embedding_provider": SettingCategory.protected,
    "retrieve_embedding_model": SettingCategory.protected,
    "cleaning_strategy": SettingCategory.protected,
    "chunking_strategy": SettingCategory.protected,
    "chunk_size": SettingCategory.protected,
    "chunk_overlap": SettingCategory.protected,
    "chunking_parent_child_enabled": SettingCategory.safe,
    "chunking_parent_size": SettingCategory.safe,
    "chunking_child_size": SettingCategory.safe,
    "chunking_contextual_enabled": SettingCategory.safe,
    "chunking_context_mode": SettingCategory.safe,
    "retrieve_hybrid_enabled": SettingCategory.safe,
    "retrieve_parent_expansion": SettingCategory.safe,
    "refine_merge_enabled": SettingCategory.safe,
    "refine_merge_max_distance": SettingCategory.safe,
    "refine_entity_boost_enabled": SettingCategory.safe,
    "refine_entity_boost_weight": SettingCategory.safe,
    "refine_rerank_stages": SettingCategory.protected,
    # Route
    "route_enabled": SettingCategory.safe,
    "route_provider": SettingCategory.safe,
    "route_model": SettingCategory.careful,
    # Pre-Retrieve
    "pre_retrieve_enabled": SettingCategory.safe,
    "pre_retrieve_strategy": SettingCategory.safe,
    "pre_retrieve_model": SettingCategory.careful,
    "pre_retrieve_max_queries": SettingCategory.safe,
    # Graph Enricher
    "graph_enricher_enabled": SettingCategory.safe,
    "graph_enricher_default_mode": SettingCategory.safe,
    "graph_enricher_gliner_threshold": SettingCategory.safe,
    "graph_enricher_trust_score_min": SettingCategory.careful,
    "graph_chat_model": SettingCategory.careful,
}

OVERRIDABLE_SETTINGS: frozenset[str] = frozenset(SETTINGS_CATEGORIES)

# ---------------------------------------------------------------------------
# Warning messages for careful settings
# ---------------------------------------------------------------------------

CAREFUL_WARNINGS: dict[str, str] = {
    "evaluate_judge_model": (
        "Future evaluations will use the new model. "
        "Existing eval scores used a different model."
    ),
    "evaluate_auto": "Toggling auto-evaluation affects background polling.",
    "evaluate_auto_poll_interval": (
        "Changes the polling frequency for auto-evaluation."
    ),
    "evaluate_auto_sample_rate": ("Changes the sampling rate for auto-evaluation."),
    "enrichment_summary_provider": (
        "Future enrichments will use the new provider. "
        "Existing summaries were generated with the previous provider."
    ),
    "enrichment_summary_model": (
        "Future enrichments will use the new model. "
        "Existing summaries were generated with the previous model."
    ),
    "enrichment_entities_provider": (
        "Entity extraction will use the new provider on the next enrichment run."
    ),
    "enrichment_keywords_provider": (
        "Keyword extraction will use the new provider on the next enrichment run."
    ),
    "refine_rerank_provider": (
        "Reranking will use the new provider on the next search query."
    ),
    "refine_rerank_model": (
        "Reranking will use the new model on the next search query."
    ),
    "refine_compress_provider": (
        "Context compression will use the new provider on the next query."
    ),
    "refine_compress_model": (
        "Context compression will use the new model on the next query."
    ),
    "refine_filter_enabled": (
        "Disabling filters removes dedup and quality filtering from results."
    ),
    "refine_rerank_enabled": (
        "Disabling reranking returns results in raw vector-similarity order."
    ),
    "refine_compress_enabled": (
        "Toggling context compression affects response generation quality."
    ),
    "embedding_credential_name": (
        "Embedding operations will use the new credential on the next run."
    ),
    "enrichment_credential_name": (
        "Enrichment operations will use the new credential on the next run."
    ),
    "llm_credential_name": (
        "LLM operations will use the new credential on the next call."
    ),
    "rerank_credential_name": (
        "Reranking will use the new credential on the next query."
    ),
    "route_model": ("Query routing will use the new model on the next classification."),
    "pre_retrieve_model": (
        "Query transformation will use the new model on the next query."
    ),
    "graph_enricher_trust_score_min": (
        "Lowering this threshold allows less-certain entities into graph context. "
        "Raising it may reduce context coverage."
    ),
    "graph_chat_model": (
        "Changing the chat model affects response quality and cost on the next request."
    ),
}

# ---------------------------------------------------------------------------
# Type validation
# ---------------------------------------------------------------------------

# Cache TypeAdapters to avoid re-creating them on every validation call
_type_adapter_cache: dict[str, TypeAdapter[Any]] = {}


def validate_setting_value(key: str, raw_value: Any) -> Any:
    """Validate and coerce *raw_value* to match the OpiKoSettings field type.

    Raises ``ValueError`` if the value cannot be coerced.
    Raises ``KeyError`` if *key* is not a known setting.
    """
    field_info = OpiKoSettings.model_fields.get(key)
    if field_info is None:
        msg = f"Unknown setting: {key!r}"
        raise KeyError(msg)

    adapter = _type_adapter_cache.get(key)
    if adapter is None:
        adapter = TypeAdapter(field_info.annotation)
        _type_adapter_cache[key] = adapter

    try:
        return adapter.validate_python(raw_value)
    except Exception as exc:
        msg = f"Invalid value for {key!r}: {exc}"
        raise ValueError(msg) from exc


def get_category(key: str) -> SettingCategory:
    """Return the category for *key*, or raise ``KeyError`` if not overridable."""
    cat = SETTINGS_CATEGORIES.get(key)
    if cat is None:
        msg = f"Setting {key!r} is not overridable"
        raise KeyError(msg)
    return cat
