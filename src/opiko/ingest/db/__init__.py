"""Database layer for the ingest module."""

from opiko.ingest.db.connections import ConnectionManager
from opiko.ingest.db.mongo_client import create_mongo_client, get_mongo_database
from opiko.ingest.db.pg_models import (
    Base,
    ChunkModel,
    DocumentModel,
    DocumentStatus,
    EmbeddingStatus,
    EnrichmentStatus,
    ErrorStep,
    FileType,
    IngestErrorModel,
    IngestJobModel,
    JobStatus,
)
from opiko.ingest.db.pg_session import (
    create_engine,
    create_session_factory,
    get_session,
)

__all__ = [
    "Base",
    "ChunkModel",
    "ConnectionManager",
    "DocumentModel",
    "DocumentStatus",
    "EmbeddingStatus",
    "EnrichmentStatus",
    "ErrorStep",
    "FileType",
    "IngestErrorModel",
    "IngestJobModel",
    "JobStatus",
    "create_engine",
    "create_mongo_client",
    "create_session_factory",
    "get_mongo_database",
    "get_session",
]
