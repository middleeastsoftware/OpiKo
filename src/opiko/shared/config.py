from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class OpiKoSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="OPIKO_")

    # General
    app_name: str = "opiko"
    log_level: str = "INFO"

    # Embedding
    embedding_provider: Literal["openai", "cohere", "local"] = "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimension: int = 1536
    embedding_batch_size: int = 100

    # Chunking
    chunk_size: int = 512
    chunk_overlap: int = 64
    chunking_strategy: Literal["semantic", "recursive"] = "semantic"

    # Vector Store
    vector_store_provider: Literal["qdrant", "chroma", "weaviate"] = "qdrant"
    vector_store_host: str = "localhost"
    vector_store_port: int = 6333
    collection_name: str = "default"

    # Document Sources
    local_docs_path: str = "./data/documents"
    s3_bucket: str | None = None
    s3_region: str | None = None

    # API Keys
    openai_api_key: str | None = None
    cohere_api_key: str | None = None

    # Indexing
    max_concurrent_tasks: int = 10
    skip_failed_docs: bool = True
