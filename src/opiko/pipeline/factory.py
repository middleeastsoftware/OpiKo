"""Factory for building a fully-wired :class:`PipelineRunner`.

Reuses the SAME collaborator construction as the FastAPI dependency layer
(``opiko.api.deps``) so the runner orchestrates exactly the engines that back
the ``/retrieve/search`` endpoint, plus the pipeline-trace persistence repos.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from opiko.pipeline.repositories.mongo_trace import MongoTraceRepo
from opiko.pipeline.repositories.pg_run import PgPipelineRunRepo
from opiko.pipeline.runner import PipelineRunner

if TYPE_CHECKING:
    from opiko.ingest.db.connections import ConnectionManager
    from opiko.pre_retrieve.pipeline import PreRetrievePipeline
    from opiko.refine.pipeline import RefinePipeline
    from opiko.retrieve.engine import SearchEngine
    from opiko.retrieve.hybrid import HybridSearchEngine
    from opiko.route.base import BaseRouter
    from opiko.shared.config import OpiKoSettings
    from opiko.shared.credentials import CredentialResolver
    from opiko.shared.settings_resolver import SettingsResolver


async def get_pipeline_runner(
    conn: ConnectionManager,
    settings: OpiKoSettings,
    resolver: CredentialResolver | None = None,
) -> PipelineRunner:
    """Build a :class:`PipelineRunner` wired to shared connections.

    Args:
        conn: Lifespan-managed connection manager (PG/Mongo/Qdrant).
        settings: Base settings instance.
        resolver: Optional credential resolver; one is built if not supplied.

    Returns:
        A runner whose router/pre_retrieve/search_engine/refine collaborators
        mirror the ``/retrieve/search`` wiring, plus PG + Mongo trace repos.
    """
    from opiko.shared.settings_resolver import SettingsResolver

    if resolver is None:
        resolver = _build_resolver(conn, settings)

    settings_resolver = SettingsResolver(settings)

    router = await _build_router(settings, resolver)
    pre_retrieve = await _build_pre_retrieve(settings, settings_resolver, resolver)
    search_engine = await _build_search_engine(
        conn, settings, resolver, settings_resolver
    )
    refine_pipeline = _build_refine_pipeline(settings_resolver, resolver)

    pg_repo = PgPipelineRunRepo(conn.pg_session_factory)
    mongo_repo = MongoTraceRepo(conn.mongo_db)

    return PipelineRunner(
        router=router,
        pre_retrieve=pre_retrieve,
        search_engine=search_engine,
        refine_pipeline=refine_pipeline,
        settings=settings_resolver,
        pg_repo=pg_repo,
        mongo_repo=mongo_repo,
    )


def _build_resolver(
    conn: ConnectionManager,
    settings: OpiKoSettings,
) -> CredentialResolver:
    """Build a CredentialResolver with an optional DB backend."""
    from opiko.ingest.repositories.pg_credential import PgCredentialRepo
    from opiko.shared.credentials import CredentialResolver

    credential_repo = None
    if settings.credential_encryption_key:
        credential_repo = PgCredentialRepo(
            conn.pg_session_factory,
            settings.credential_encryption_key,
        )
    return CredentialResolver(settings, credential_repo)


async def _build_router(
    settings: OpiKoSettings,
    resolver: CredentialResolver,
) -> BaseRouter | None:
    """Build the query router, or None when routing is disabled."""
    if not settings.route_enabled:
        return None
    from opiko.route.factory import get_router

    return await get_router(settings, resolver)


async def _build_pre_retrieve(
    settings: OpiKoSettings,
    settings_resolver: SettingsResolver,
    resolver: CredentialResolver,
) -> PreRetrievePipeline | None:
    """Build the pre-retrieve pipeline, or None when disabled."""
    if not settings_resolver.pre_retrieve_enabled:
        return None
    from opiko.pre_retrieve.factory import get_query_transformer
    from opiko.pre_retrieve.pipeline import PreRetrievePipeline

    transformer = await get_query_transformer(
        settings_resolver.pre_retrieve_strategy, settings, resolver
    )
    return PreRetrievePipeline(transformer)


async def _build_search_engine(
    conn: ConnectionManager,
    settings: OpiKoSettings,
    resolver: CredentialResolver,
    settings_resolver: SettingsResolver,
) -> SearchEngine | HybridSearchEngine:
    """Build the search engine (hybrid when enabled), mirroring deps.py."""
    from opiko.api.deps import get_search_engine

    engine = await get_search_engine(conn, settings, resolver, settings_resolver)
    if settings_resolver.retrieve_hybrid_enabled:
        from opiko.retrieve.hybrid import HybridSearchEngine
        from opiko.retrieve.sparse import PgSparseSearcher

        sparse = PgSparseSearcher(conn.pg_session_factory)
        return HybridSearchEngine(engine, sparse)
    return engine


def _build_refine_pipeline(
    settings_resolver: SettingsResolver,
    resolver: CredentialResolver,
) -> RefinePipeline:
    """Build the refine pipeline, mirroring deps.py."""
    from opiko.refine.pipeline import RefinePipeline

    return RefinePipeline(settings=settings_resolver, resolver=resolver)


__all__ = ["get_pipeline_runner"]
