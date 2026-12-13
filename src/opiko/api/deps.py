"""FastAPI dependency injection functions."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, cast

from fastapi import Depends, Request

from opiko.ingest.db.connections import ConnectionManager
from opiko.shared.config import OpiKoSettings
from opiko.shared.credentials import CredentialResolver
from opiko.shared.settings_resolver import SettingsResolver

from opiko.graph.client import GraphClient
from opiko.graph.enricher import GraphEnricher
from opiko.graph.gliner import GLiNERLinker
from opiko.graph.models import GraphMode

if TYPE_CHECKING:
    from opiko.evaluate.engine import EvalEngine
    from opiko.ingest.jobs.embed_job import EmbedJob
    from opiko.ingest.jobs.enrich_job import EnrichJob
    from opiko.ingest.pipeline import IngestPipeline
    from opiko.ingest.upload import UploadHandler
    from opiko.pipeline.repositories.mongo_trace import MongoTraceRepo
    from opiko.pipeline.repositories.pg_run import PgPipelineRunRepo
    from opiko.pipeline.runner import PipelineRunner
    from opiko.pre_retrieve.pipeline import PreRetrievePipeline
    from opiko.refine.pipeline import RefinePipeline
    from opiko.retrieve.engine import SearchEngine
    from opiko.retrieve.hybrid import HybridSearchEngine
    from opiko.route.base import BaseRouter


def get_connections(request: Request) -> ConnectionManager:
    """Get the shared ConnectionManager from app state."""
    return cast(ConnectionManager, request.app.state.connections)


def get_settings(request: Request) -> OpiKoSettings:
    """Get the shared settings from app state."""
    return cast(OpiKoSettings, request.app.state.settings)


def get_settings_resolver(request: Request) -> SettingsResolver:
    """Get the shared SettingsResolver from app state."""
    return cast(SettingsResolver, request.app.state.settings_resolver)


ConnDep = Annotated[ConnectionManager, Depends(get_connections)]
SettingsDep = Annotated[OpiKoSettings, Depends(get_settings)]
SettingsResolverDep = Annotated[SettingsResolver, Depends(get_settings_resolver)]


def get_credential_resolver(
    conn: ConnDep,
    settings: SettingsDep,
) -> CredentialResolver:
    """Build a CredentialResolver with optional DB backend."""
    from opiko.ingest.repositories.pg_credential import PgCredentialRepo

    credential_repo = None
    if settings.credential_encryption_key:
        credential_repo = PgCredentialRepo(
            conn.pg_session_factory,
            settings.credential_encryption_key,
        )
    return CredentialResolver(settings, credential_repo)


ResolverDep = Annotated[CredentialResolver, Depends(get_credential_resolver)]


async def get_search_engine(
    conn: ConnDep,
    settings: SettingsDep,
    resolver: ResolverDep,
    settings_resolver: SettingsResolverDep,
) -> SearchEngine:
    """Build a SearchEngine wired to shared connections."""
    from opiko.ingest.repositories.mongo_enrichment import MongoEnrichmentRepo
    from opiko.ingest.repositories.mongo_metadata import MongoMetadataRepo
    from opiko.ingest.repositories.pg_chunk import PgChunkRepo
    from opiko.ingest.repositories.pg_document import PgDocumentRepo
    from opiko.ingest.repositories.vector_store import (
        BaseVectorStore,
        QdrantVectorStore,
    )
    from opiko.retrieve.embeddings import get_query_embedder
    from opiko.retrieve.engine import SearchEngine as _SearchEngine
    from opiko.retrieve.filters import FilterBuilder
    from opiko.retrieve.hydrator import ResultHydrator
    from opiko.retrieve.logger import SearchLogger
    from opiko.retrieve.repository import PgSearchLogRepo

    doc_repo = PgDocumentRepo(conn.pg_session_factory)
    chunk_repo = PgChunkRepo(conn.pg_session_factory)
    metadata_repo = MongoMetadataRepo(conn.mongo_db)
    enrichment_repo = MongoEnrichmentRepo(conn.mongo_db)
    vector_store: BaseVectorStore = QdrantVectorStore(conn.qdrant_client)

    if settings.quantize_enabled:
        from opiko.quantize.vector_store import QuantizedVectorStoreWrapper

        vector_store = QuantizedVectorStoreWrapper(
            inner=vector_store,
            dimension=settings.embedding_dimensions,
            bits=settings.quantize_bits,
            seed=settings.quantize_seed,
        )

    log_repo = PgSearchLogRepo(conn.pg_session_factory)

    embedder = await get_query_embedder(settings, resolver=resolver)
    filter_builder = FilterBuilder(doc_repo, metadata_repo)
    hydrator = ResultHydrator(chunk_repo, enrichment_repo, settings=settings_resolver)
    search_logger = SearchLogger(log_repo)

    return _SearchEngine(
        embedder=embedder,
        vector_store=vector_store,
        filter_builder=filter_builder,
        hydrator=hydrator,
        search_logger=search_logger,
        settings=settings_resolver,
    )


async def get_search_engine_or_hybrid(
    conn: ConnDep,
    settings: SettingsDep,
    resolver: ResolverDep,
    settings_resolver: SettingsResolverDep,
) -> SearchEngine | HybridSearchEngine:
    """Return HybridSearchEngine when hybrid is enabled, else SearchEngine."""
    engine = await get_search_engine(conn, settings, resolver, settings_resolver)
    if settings_resolver.retrieve_hybrid_enabled:
        from opiko.retrieve.hybrid import HybridSearchEngine as _HybridSearchEngine
        from opiko.retrieve.sparse import PgSparseSearcher

        sparse = PgSparseSearcher(conn.pg_session_factory)
        return _HybridSearchEngine(engine, sparse)
    return engine


async def get_ingest_pipeline(
    conn: ConnDep,
    settings: SettingsDep,
) -> IngestPipeline:
    """Build an IngestPipeline wired to shared connections."""
    from opiko.ingest.factories import build_ingest_pipeline

    return await build_ingest_pipeline(conn, settings)


async def get_upload_handler(
    conn: ConnDep,
    settings: SettingsDep,
) -> UploadHandler:
    """Build an UploadHandler wired to shared connections."""
    from opiko.ingest.factories import build_ingest_pipeline
    from opiko.ingest.loaders.registry import create_default_registry
    from opiko.ingest.upload import UploadHandler as _UploadHandler

    pipeline = await build_ingest_pipeline(conn, settings)
    registry = create_default_registry()
    return _UploadHandler(pipeline, registry, settings)


async def get_embed_job(
    conn: ConnDep,
    settings: SettingsDep,
    resolver: ResolverDep,
    settings_resolver: SettingsResolverDep,
) -> EmbedJob:
    """Build an EmbedJob wired to shared connections."""
    from opiko.ingest.embeddings.factory import get_embedder
    from opiko.ingest.jobs.embed_job import EmbedJob as _EmbedJob
    from opiko.ingest.repositories.pg_chunk import PgChunkRepo
    from opiko.ingest.repositories.pg_document import PgDocumentRepo
    from opiko.ingest.repositories.vector_store import (
        BaseVectorStore,
        QdrantVectorStore,
    )

    chunk_repo = PgChunkRepo(conn.pg_session_factory)
    doc_repo = PgDocumentRepo(conn.pg_session_factory)
    vector_store: BaseVectorStore = QdrantVectorStore(conn.qdrant_client)

    if settings.quantize_enabled:
        from opiko.quantize.vector_store import QuantizedVectorStoreWrapper

        vector_store = QuantizedVectorStoreWrapper(
            inner=vector_store,
            dimension=settings.embedding_dimensions,
            bits=settings.quantize_bits,
            seed=settings.quantize_seed,
        )

    embedder = await get_embedder(settings, resolver=resolver)

    return _EmbedJob(
        embedder=embedder,
        chunk_repo=chunk_repo,
        vector_store=vector_store,
        settings=settings_resolver,
        doc_repo=doc_repo,
    )


async def get_enrich_job(
    conn: ConnDep,
    settings: SettingsDep,
    resolver: ResolverDep,
    settings_resolver: SettingsResolverDep,
) -> EnrichJob:
    """Build an EnrichJob wired to shared connections."""
    from opiko.ingest.enrichment.scheduler import get_enrichers
    from opiko.ingest.jobs.enrich_job import EnrichJob as _EnrichJob
    from opiko.ingest.repositories.mongo_enrichment import MongoEnrichmentRepo
    from opiko.ingest.repositories.pg_chunk import PgChunkRepo

    chunk_repo = PgChunkRepo(conn.pg_session_factory)
    enrichment_repo = MongoEnrichmentRepo(conn.mongo_db)
    enrichers = await get_enrichers(settings, resolver=resolver)

    return _EnrichJob(
        enrichers=enrichers,
        chunk_repo=chunk_repo,
        enrichment_repo=enrichment_repo,
        settings=settings_resolver,
    )


async def get_eval_engine(
    conn: ConnDep,
    settings: SettingsDep,
    resolver: ResolverDep,
    settings_resolver: SettingsResolverDep,
) -> EvalEngine:
    """Build an EvalEngine wired to shared connections."""
    from opiko.evaluate.engine import EvalEngine as _EvalEngine
    from opiko.evaluate.feedback import FeedbackAnalyzer
    from opiko.evaluate.judge import JudgeLLM
    from opiko.evaluate.logger import EvalLogger
    from opiko.evaluate.metrics.citation import CitationAccuracyMetric
    from opiko.evaluate.metrics.ragas_adapter import RagasAdapter
    from opiko.evaluate.repository import PgEvalLogRepo
    from opiko.generate.llm.factory import get_llm_client

    client = await get_llm_client(
        model=settings_resolver.evaluate_judge_model,
        settings=settings,
        temperature=0.0,
        max_tokens=1024,
        resolver=resolver,
    )
    judge = JudgeLLM(client)
    ragas = RagasAdapter(judge)
    citation = CitationAccuracyMetric(judge)
    feedback = FeedbackAnalyzer(settings_resolver)
    repo = PgEvalLogRepo(conn.pg_session_factory)
    eval_logger = EvalLogger(repo)

    return _EvalEngine(
        ragas=ragas,
        citation_metric=citation,
        feedback_analyzer=feedback,
        logger=eval_logger,
        settings=settings_resolver,
    )


async def get_refine_pipeline(
    settings: SettingsDep,
    resolver: ResolverDep,
    settings_resolver: SettingsResolverDep,
) -> RefinePipeline:
    """Build a RefinePipeline wired to shared connections."""
    from opiko.refine.pipeline import RefinePipeline as _RefinePipeline

    return _RefinePipeline(
        settings=settings_resolver,
        resolver=resolver,
    )


RefineDep = Annotated["RefinePipeline", Depends(get_refine_pipeline)]


async def get_graph_enricher(
    conn: ConnectionManager,
    settings_resolver: SettingsResolver,
    collection: str | None = None,
) -> GraphEnricher | None:
    """Build a GraphEnricher, or None when Neo4j is unavailable.

    Resolves per-collection overrides for ``graph_enricher_enabled`` and
    ``graph_enricher_default_mode`` when *collection* is provided.

    This is called directly by route handlers (not via ``Depends``),
    because ``collection`` comes from the already-parsed request body.
    """
    from loguru import logger

    # Start with global/system-level defaults
    effective_enabled = settings_resolver.graph_enricher_enabled
    effective_mode = settings_resolver.graph_enricher_default_mode
    effective_threshold = settings_resolver.graph_enricher_gliner_threshold
    effective_trust_min = settings_resolver.graph_enricher_trust_score_min

    # Apply collection-level overrides when available
    if collection:
        try:
            from opiko.shared.repositories.pg_collection_settings import (
                PgCollectionSettingsRepo,
            )

            repo = PgCollectionSettingsRepo(conn.pg_session_factory)
            col_settings = await repo.get_all(collection)
            if "graph_enricher_enabled" in col_settings:
                effective_enabled = col_settings["graph_enricher_enabled"]
            if "graph_enricher_default_mode" in col_settings:
                effective_mode = col_settings["graph_enricher_default_mode"]
            if "graph_enricher_gliner_threshold" in col_settings:
                effective_threshold = col_settings["graph_enricher_gliner_threshold"]
        except Exception:
            logger.opt(exception=True).warning(
                "Failed to fetch collection settings for '{}' — using global defaults",
                collection,
            )

    if not effective_enabled:
        return None
    if conn.neo4j_driver is None:
        return None
    client = GraphClient(conn.neo4j_driver, trust_score_min=effective_trust_min)
    linker = GLiNERLinker(
        model_name=settings_resolver.graph_enricher_gliner_model,
        threshold=effective_threshold,
    )
    return GraphEnricher(
        client=client,
        linker=linker,
        default_mode=GraphMode(effective_mode),
    )


async def get_pre_retrieve_pipeline(
    settings: SettingsDep,
    settings_resolver: SettingsResolverDep,
    resolver: ResolverDep,
) -> PreRetrievePipeline | None:
    """Build a PreRetrievePipeline if pre-retrieval is enabled, else None."""
    if not settings_resolver.pre_retrieve_enabled:
        return None

    from opiko.pre_retrieve.factory import get_query_transformer
    from opiko.pre_retrieve.pipeline import PreRetrievePipeline as _PreRetrievePipeline

    transformer = await get_query_transformer(
        settings_resolver.pre_retrieve_strategy, settings, resolver
    )
    return _PreRetrievePipeline(transformer)


PreRetrieveDep = Annotated[
    "PreRetrievePipeline | None", Depends(get_pre_retrieve_pipeline)
]


async def get_query_router(
    settings: SettingsDep,
    settings_resolver: SettingsResolverDep,
    resolver: ResolverDep,
) -> BaseRouter | None:
    """Build a query router if routing is enabled, else None."""
    if not settings_resolver.route_enabled:
        return None

    from opiko.route.factory import get_router

    return await get_router(settings, resolver)


RouterDep = Annotated["BaseRouter | None", Depends(get_query_router)]


async def get_pipeline_runner(
    conn: ConnDep,
    settings: SettingsDep,
    resolver: ResolverDep,
) -> PipelineRunner:
    """Build a PipelineRunner wired to shared connections."""
    from opiko.pipeline.factory import get_pipeline_runner as _build_runner

    return await _build_runner(conn, settings, resolver)


def get_pipeline_run_repo(conn: ConnDep) -> PgPipelineRunRepo:
    """Build a PgPipelineRunRepo over the shared PG session factory."""
    from opiko.pipeline.repositories.pg_run import PgPipelineRunRepo

    return PgPipelineRunRepo(conn.pg_session_factory)


def get_pipeline_trace_repo(conn: ConnDep) -> MongoTraceRepo:
    """Build a MongoTraceRepo over the shared Mongo database."""
    from opiko.pipeline.repositories.mongo_trace import MongoTraceRepo

    return MongoTraceRepo(conn.mongo_db)


PipelineRunnerDep = Annotated["PipelineRunner", Depends(get_pipeline_runner)]
PipelineRunRepoDep = Annotated["PgPipelineRunRepo", Depends(get_pipeline_run_repo)]
PipelineTraceRepoDep = Annotated["MongoTraceRepo", Depends(get_pipeline_trace_repo)]
