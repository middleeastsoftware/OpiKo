"""Shared factory functions for pipeline and coordinator construction."""

from __future__ import annotations

from typing import TYPE_CHECKING

from loguru import logger

if TYPE_CHECKING:
    from opiko.ingest.db.connections import ConnectionManager
    from opiko.ingest.pipeline import IngestPipeline
    from opiko.shared.config import OpiKoSettings


async def build_ingest_pipeline(
    conn: ConnectionManager,
    settings: OpiKoSettings,
) -> IngestPipeline:
    """Build a fully-wired IngestPipeline from connections and settings."""
    from opiko.ingest.chunking.factory import get_chunker
    from opiko.ingest.coordinator import StoreCoordinator
    from opiko.ingest.loaders.registry import create_default_registry
    from opiko.ingest.pipeline import IngestPipeline as _IngestPipeline
    from opiko.ingest.repositories.mongo_enrichment import MongoEnrichmentRepo
    from opiko.ingest.repositories.mongo_metadata import MongoMetadataRepo
    from opiko.ingest.repositories.pg_chunk import PgChunkRepo
    from opiko.ingest.repositories.pg_document import PgDocumentRepo
    from opiko.ingest.repositories.pg_job import PgJobRepo
    from opiko.ingest.repositories.vector_store import QdrantVectorStore

    doc_repo = PgDocumentRepo(conn.pg_session_factory)
    chunk_repo = PgChunkRepo(conn.pg_session_factory)
    job_repo = PgJobRepo(conn.pg_session_factory)
    metadata_repo = MongoMetadataRepo(conn.mongo_db)
    enrichment_repo = MongoEnrichmentRepo(conn.mongo_db)
    vector_store = QdrantVectorStore(conn.qdrant_client)

    coordinator = StoreCoordinator(
        pg_document_repo=doc_repo,
        pg_chunk_repo=chunk_repo,
        pg_job_repo=job_repo,
        mongo_metadata_repo=metadata_repo,
        mongo_enrichment_repo=enrichment_repo,
        vector_store=vector_store,
        settings=settings,
        object_store=conn.object_store,
    )

    registry = create_default_registry()
    chunker = get_chunker(settings=settings)

    post_ingest_hooks: list = []
    if (
        getattr(settings, "graph_enricher_enabled", False)
        and getattr(settings, "kg_api_base_url", "")
        and getattr(settings, "kg_api_key", "")
    ):
        from opiko.graph.hook import KnowledgeGraphIngestHook

        post_ingest_hooks.append(
            KnowledgeGraphIngestHook(
                kg_api_base_url=settings.kg_api_base_url,
                kg_api_key=settings.kg_api_key,
            )
        )
        logger.info("Knowledge Graph ingest hook registered")

    return _IngestPipeline(
        registry=registry,
        chunker=chunker,
        coordinator=coordinator,
        doc_repo=doc_repo,
        job_repo=job_repo,
        settings=settings,
        post_ingest_hooks=post_ingest_hooks,
    )
