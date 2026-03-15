"""OpiKo configuration via Pydantic Settings."""

from urllib.parse import quote_plus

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
        user = quote_plus(self.mongo_user)
        password = quote_plus(self.mongo_password)
        params = "&".join([
            f"authSource={self.mongo_auth_source}",
            "retryWrites=true",
            "connectTimeoutMS=10000",
            "serverSelectionTimeoutMS=30000",
            f"maxPoolSize={self.mongo_max_pool_size}",
            f"minPoolSize={self.mongo_min_pool_size}",
        ])
        return (
            f"mongodb://{user}:{password}"
            f"@{self.mongo_host}:{self.mongo_port}"
            f"/{self.mongo_database}?{params}"
        )

    # Qdrant
    qdrant_host: str = "localhost"
    qdrant_port: int = 6333
    qdrant_grpc_port: int = 6334

    # Embedding
    embedding_provider: str = "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    embedding_batch_size: int = 100
    openai_api_key: str | None = None
    cohere_api_key: str | None = None

    # Credentials
    credential_encryption_key: str | None = None

    # Chunking
    chunking_strategy: str = "recursive"
    chunk_size: int = 512
    chunk_overlap: int = 50

    # Pipeline
    pipeline_concurrency: int = 4
    pipeline_batch_size: int = 50

    # Batching (StoreCoordinator)
    write_batch_threshold: int = 100  # chunks >= this triggers micro-batching
    write_batch_size: int = 50  # micro-batch size

    # Logging
    log_level: str = "INFO"
    log_format: str = "json"

    # OpenTelemetry
    otel_enabled: bool = False
    otel_endpoint: str = "http://localhost:4317"
    otel_service_name: str = "opiko"


def get_settings() -> OpiKoSettings:
    """Create settings instance."""
    return OpiKoSettings()
