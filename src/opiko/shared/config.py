"""OpiKo configuration via Pydantic Settings."""

import base64
import binascii
from urllib.parse import quote_plus

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class OpiKoSettings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="OPIKO_",
        case_sensitive=False,
    )

    # PostgreSQL
    pg_host: str = "localhost"
    pg_port: int = 5432
    pg_user: str = "opiko"
    pg_password: str = "opiko"
    pg_database: str = "opiko"
    pg_pool_size: int = 10
    pg_max_overflow: int = 10
    pg_pool_timeout: int = 30
    pg_connect_timeout: int = 10

    @property
    def pg_dsn(self) -> str:
        user = quote_plus(self.pg_user)
        password = quote_plus(self.pg_password)
        return (
            f"postgresql+asyncpg://{user}:{password}"
            f"@{self.pg_host}:{self.pg_port}/{self.pg_database}"
        )

    # MongoDB
    mongo_host: str = "localhost"
    mongo_port: int = 27017
    mongo_user: str = "opiko"
    mongo_password: str = "opiko"
    mongo_database: str = "opiko"
    mongo_auth_source: str = "admin"
    mongo_max_pool_size: int = 50
    mongo_min_pool_size: int = 10

    @property
    def mongo_dsn(self) -> str:
        params_list = [
            "retryWrites=true",
            "connectTimeoutMS=10000",
            "serverSelectionTimeoutMS=30000",
            f"maxPoolSize={self.mongo_max_pool_size}",
            f"minPoolSize={self.mongo_min_pool_size}",
        ]
        if self.mongo_user and self.mongo_password:
            user = quote_plus(self.mongo_user)
            password = quote_plus(self.mongo_password)
            auth = f"{user}:{password}@"
            params_list.insert(0, f"authSource={self.mongo_auth_source}")
        else:
            auth = ""
        params = "&".join(params_list)
        return (
            f"mongodb://{auth}{self.mongo_host}:{self.mongo_port}"
            f"/{self.mongo_database}?{params}"
        )

    # Qdrant
    qdrant_host: str = "localhost"
    qdrant_port: int = 6333
    qdrant_grpc_port: int = 6334

    # Neo4j
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = ""
    neo4j_max_connection_pool_size: int = 50
    neo4j_enabled: bool = True

    # Graph Enricher
    graph_enricher_enabled: bool = True
    graph_enricher_default_mode: str = "PARALLEL_HYBRID"
    graph_enricher_gliner_model: str = "urchade/gliner_multi-v2.1"
    graph_enricher_gliner_threshold: float = 0.5
    graph_enricher_trust_score_min: float = 0.6
    graph_chat_model: str = "gpt-4o"

    # Knowledge Graph API
    kg_api_base_url: str = "http://localhost:8000"
    kg_api_key: str = ""

    # Embedding
    embedding_provider: str = "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    embedding_batch_size: int = 100
    openai_api_key: str | None = None
    openai_api_base: str | None = None  # Override base URL (e.g., gateway proxy)
    cohere_api_key: str | None = None

    # Credentials
    credential_encryption_key: str | None = None

    @field_validator("credential_encryption_key", mode="before")
    @classmethod
    def validate_fernet_key(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        try:
            decoded = base64.urlsafe_b64decode(v)
        except (binascii.Error, ValueError) as exc:
            raise ValueError(
                "OPIKO_CREDENTIAL_ENCRYPTION_KEY is set but is not a valid "
                "Fernet key (must be 32 url-safe base64-encoded bytes). "
                "Generate one with: python -c "
                '"from cryptography.fernet import Fernet; '
                'print(Fernet.generate_key().decode())"'
            ) from exc
        if len(decoded) != 32:
            raise ValueError(
                f"OPIKO_CREDENTIAL_ENCRYPTION_KEY decoded to {len(decoded)} "
                "bytes, expected 32"
            )
        return v

    # Credential name overrides (use specific named credentials per role)
    embedding_credential_name: str | None = None
    enrichment_credential_name: str | None = None
    llm_credential_name: str | None = None
    rerank_credential_name: str | None = None

    # Cleaning
    cleaning_strategy: str = "whitespace_normalizer"

    # Chunking
    chunking_strategy: str = "recursive"
    chunk_size: int = 512
    chunk_overlap: int = 50
    chunking_parent_child_enabled: bool = False
    chunking_parent_size: int = 2048
    chunking_child_size: int = 256
    chunking_contextual_enabled: bool = False
    chunking_context_mode: str = "header"

    # Pipeline
    pipeline_concurrency: int = 4
    pipeline_batch_size: int = 50

    # Batching (StoreCoordinator)
    write_batch_threshold: int = 100  # chunks >= this triggers micro-batching
    write_batch_size: int = 50  # micro-batch size

    # Enrichment
    enrichment_summary_provider: str = "openai"
    enrichment_summary_model: str = "gpt-4o-mini"
    enrichment_entities_provider: str = "keybert"
    enrichment_keywords_provider: str = "keybert"
    enrichment_batch_size: int = 20
    anthropic_api_key: str | None = None

    # Azure OpenAI
    azure_openai_api_key: str | None = None
    azure_openai_api_base: str | None = None

    # Ollama
    ollama_api_base: str = "http://localhost:11434"

    # Object Storage (S3-compatible)
    object_store_enabled: bool = False
    object_store_endpoint: str = "http://localhost:3900"
    object_store_access_key: str = ""
    object_store_secret_key: str = ""
    object_store_bucket: str = "opiko-documents"
    object_store_region: str = "garage"

    # Upload
    upload_dir: str | None = None
    max_upload_size_mb: int = 50

    # File Watcher
    watch_debounce_seconds: float = 1.0
    watch_poll_delay_ms: int = 300
    watch_shutdown_timeout: int = 30

    # Route
    route_enabled: bool = False
    route_provider: str = "rule"
    route_model: str = "gpt-4o-mini"

    # Pre-Retrieve
    pre_retrieve_enabled: bool = False
    pre_retrieve_strategy: str = "rewrite"
    pre_retrieve_model: str = "gpt-4o-mini"
    pre_retrieve_max_queries: int = 5

    # Retrieve
    retrieve_top_k: int = 5
    retrieve_score_threshold: float = 0.3
    retrieve_collection: str | None = None
    retrieve_embedding_provider: str | None = None
    retrieve_embedding_model: str | None = None
    retrieve_hybrid_enabled: bool = False
    retrieve_parent_expansion: bool = False

    # Refine
    refine_filter_enabled: bool = True
    refine_dedup_semantic_threshold: float = 0.95
    refine_min_chunk_length: int = 20
    refine_rerank_enabled: bool = True
    refine_rerank_provider: str = "cohere"
    refine_rerank_model: str | None = None
    refine_top_n: int = 3
    refine_rerank_threshold: float | None = None
    refine_merge_enabled: bool = False
    refine_merge_max_distance: int = 1
    refine_entity_boost_enabled: bool = False
    refine_entity_boost_weight: float = 0.1
    refine_rerank_stages: str | None = None
    refine_compress_enabled: bool = False
    refine_compress_provider: str = "openai"
    refine_compress_model: str | None = None

    # Collections
    default_collection: str = "default"

    # Logging
    log_level: str = "INFO"
    log_format: str = "json"

    # OpenTelemetry
    otel_enabled: bool = False
    otel_endpoint: str = "http://localhost:4317"
    otel_service_name: str = "opiko"

    # API
    api_request_timeout: float = 30.0
    health_check_timeout: float = 10.0
    # Per-call upper bound for LLM requests (route / pre_retrieve / refine LLM
    # rerank / citation judge). Bounds worst-case latency; on timeout the
    # enhancement stage degrades gracefully. Raise for slow local models.
    llm_request_timeout: float = 30.0

    # Evaluate
    evaluate_judge_model: str = "gpt-4o"
    evaluate_faithfulness_threshold: float = 0.7
    evaluate_answer_relevancy_threshold: float = 0.7
    evaluate_context_precision_threshold: float = 0.7
    evaluate_context_recall_threshold: float = 0.7
    evaluate_hallucination_threshold: float = 0.3
    evaluate_citation_accuracy_threshold: float = 0.7
    evaluate_overall_threshold: float = 0.7
    evaluate_auto_retry: bool = False
    evaluate_auto: bool = False
    evaluate_auto_poll_interval: int = 60
    evaluate_auto_sample_rate: float = 1.0
    evaluate_metric_weights: dict[str, float] | None = None

    # Quantization (TurboQuant)
    quantize_enabled: bool = False
    quantize_bits: int = 4
    quantize_seed: int = 42
    quantize_cache_enabled: bool = False
    quantize_cache_max_size: int = 10000


def qdrant_collection_name(model_name: str) -> str:
    """Derive a Qdrant collection name from an embedding model name."""
    safe = model_name.replace("/", "_").replace(" ", "_")
    return f"opiko_{safe}"


def get_settings() -> OpiKoSettings:
    """Create settings instance."""
    return OpiKoSettings()
