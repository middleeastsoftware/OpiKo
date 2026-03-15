"""OpiKo CLI — Click-based command interface."""

from __future__ import annotations

import asyncio

import click

from opiko.shared.config import get_settings


@click.group()
@click.version_option(package_name="opiko")
def cli() -> None:
    """OpiKo — Modular RAG System."""


@cli.group()
def ingest() -> None:
    """Document ingestion pipeline."""


@ingest.command()
@click.option("--source", required=True, help="Source path or URI.")
@click.option(
    "--profile",
    default=None,
    help="Source profile name.",
)
def run(source: str, profile: str | None) -> None:
    """Run ingest pipeline."""
    asyncio.run(_run_pipeline(source, profile))


async def _run_pipeline(
    source: str,
    profile_name: str | None,
) -> None:
    from opiko.ingest.chunking.factory import get_chunker
    from opiko.ingest.coordinator import StoreCoordinator
    from opiko.ingest.db.connections import ConnectionManager
    from opiko.ingest.loaders.registry import (
        create_default_registry,
    )
    from opiko.ingest.pipeline import IngestPipeline
    from opiko.ingest.repositories.mongo_enrichment import (
        MongoEnrichmentRepo,
    )
    from opiko.ingest.repositories.mongo_metadata import (
        MongoMetadataRepo,
    )
    from opiko.ingest.repositories.pg_chunk import PgChunkRepo
    from opiko.ingest.repositories.pg_document import (
        PgDocumentRepo,
    )
    from opiko.ingest.repositories.pg_job import PgJobRepo
    from opiko.ingest.repositories.vector_store import (
        QdrantVectorStore,
    )
    from opiko.shared.logging import setup_logging
    from opiko.shared.profiles import load_profile
    from opiko.shared.telemetry import setup_telemetry, shutdown_telemetry

    settings = get_settings()
    setup_logging(settings.log_level, settings.log_format)
    setup_telemetry(settings)

    profile = None
    if profile_name:
        profile = load_profile(profile_name)
        if profile is None:
            click.echo(
                f"Warning: profile '{profile_name}' not found",
            )

    async with ConnectionManager(settings) as conn:
        doc_repo = PgDocumentRepo(conn.pg_session_factory)
        chunk_repo = PgChunkRepo(conn.pg_session_factory)
        job_repo = PgJobRepo(conn.pg_session_factory)
        metadata_repo = MongoMetadataRepo(conn.mongo_db)
        enrichment_repo = MongoEnrichmentRepo(conn.mongo_db)
        vector_store = QdrantVectorStore(conn.qdrant_client)

        coordinator = StoreCoordinator(
            session_factory=conn.pg_session_factory,
            doc_repo=doc_repo,
            chunk_repo=chunk_repo,
            metadata_repo=metadata_repo,
            enrichment_repo=enrichment_repo,
            vector_store=vector_store,
            settings=settings,
        )

        registry = create_default_registry()
        chunker = get_chunker(
            config=profile.chunking if profile else None,
            settings=settings,
        )

        pipeline = IngestPipeline(
            registry=registry,
            chunker=chunker,
            coordinator=coordinator,
            doc_repo=doc_repo,
            job_repo=job_repo,
            settings=settings,
        )

        report = await pipeline.run(source, profile)

        click.echo(f"Job {report.job.id}: {report.job.status}")
        click.echo(
            f"  Succeeded: {report.job.succeeded}  "
            f"Failed: {report.job.failed}  "
            f"Skipped: {report.job.skipped}",
        )
        if report.errors:
            click.echo(f"  Errors: {len(report.errors)}")
            for err in report.errors:
                click.echo(f"    - {err.error_type}: {err.message}")

    shutdown_telemetry()


@ingest.command()
@click.argument("job_id", required=False)
def status(job_id: str | None) -> None:
    """Show ingest job status."""
    asyncio.run(_show_status(job_id))


async def _show_status(job_id: str | None) -> None:
    import uuid as _uuid

    from opiko.ingest.db.connections import ConnectionManager
    from opiko.ingest.repositories.pg_job import PgJobRepo

    settings = get_settings()
    async with ConnectionManager(settings) as conn:
        job_repo = PgJobRepo(conn.pg_session_factory)

        if job_id is None:
            jobs = await job_repo.list(limit=20)
            if not jobs:
                click.echo("No ingest jobs found.")
                return
            click.echo(
                f"{'JOB ID':36s}  {'STATUS':10s}  {'DOCS':>4s}  "
                f"{'OK':>4s}  {'FAIL':>4s}  {'SKIP':>4s}  "
                f"{'STARTED':19s}  {'DURATION':>8s}",
            )
            for j in jobs:
                started = j.started_at.strftime("%Y-%m-%d %H:%M:%S")
                dur = f"{j.duration_seconds:.1f}s" if j.duration_seconds else "-"
                click.echo(
                    f"{j.id!s:36s}  {j.status:10s}  "
                    f"{j.total_docs:4d}  {j.succeeded:4d}  "
                    f"{j.failed:4d}  {j.skipped:4d}  "
                    f"{started:19s}  {dur:>8s}",
                )
        else:
            try:
                uid = _uuid.UUID(job_id)
            except ValueError:
                click.echo(f"Invalid job ID: {job_id}")
                return

            job = await job_repo.get_by_id(uid)
            if job is None:
                click.echo(f"Job {job_id} not found.")
                return

            click.echo(f"Job:       {job.id}")
            click.echo(f"Status:    {job.status}")
            click.echo(f"Profile:   {job.profile or '-'}")
            click.echo(f"Total:     {job.total_docs}")
            click.echo(f"Succeeded: {job.succeeded}")
            click.echo(f"Failed:    {job.failed}")
            click.echo(f"Skipped:   {job.skipped}")
            click.echo(
                f"Started:   {job.started_at.strftime('%Y-%m-%d %H:%M:%S')}",
            )
            if job.completed_at:
                click.echo(
                    f"Completed: {job.completed_at.strftime('%Y-%m-%d %H:%M:%S')}",
                )
            if job.duration_seconds is not None:
                click.echo(f"Duration:  {job.duration_seconds:.1f}s")

            errors = await job_repo.get_errors(uid)
            if errors:
                click.echo(f"\nErrors ({len(errors)}):")
                for err in errors:
                    click.echo(
                        f"  [{err.step}] {err.error_type}: {err.message}",
                    )


@ingest.command()
@click.argument("job_id")
@click.option("--profile", default=None, help="Source profile for retry.")
def retry(job_id: str, profile: str | None) -> None:
    """Retry failed documents from a job."""
    asyncio.run(_retry_job(job_id, profile))


async def _retry_job(job_id: str, profile_name: str | None) -> None:
    import uuid as _uuid

    from opiko.ingest.chunking.factory import get_chunker
    from opiko.ingest.coordinator import StoreCoordinator
    from opiko.ingest.db.connections import ConnectionManager
    from opiko.ingest.loaders.registry import create_default_registry
    from opiko.ingest.pipeline import IngestPipeline
    from opiko.ingest.repositories.mongo_enrichment import MongoEnrichmentRepo
    from opiko.ingest.repositories.mongo_metadata import MongoMetadataRepo
    from opiko.ingest.repositories.pg_chunk import PgChunkRepo
    from opiko.ingest.repositories.pg_document import PgDocumentRepo
    from opiko.ingest.repositories.pg_job import PgJobRepo
    from opiko.ingest.repositories.vector_store import QdrantVectorStore
    from opiko.shared.logging import setup_logging
    from opiko.shared.profiles import load_profile
    from opiko.shared.telemetry import setup_telemetry, shutdown_telemetry

    settings = get_settings()
    setup_logging(settings.log_level, settings.log_format)
    setup_telemetry(settings)

    try:
        uid = _uuid.UUID(job_id)
    except ValueError:
        click.echo(f"Invalid job ID: {job_id}")
        return

    profile = None
    if profile_name:
        profile = load_profile(profile_name)
        if profile is None:
            click.echo(f"Warning: profile '{profile_name}' not found")

    async with ConnectionManager(settings) as conn:
        job_repo = PgJobRepo(conn.pg_session_factory)
        doc_repo = PgDocumentRepo(conn.pg_session_factory)
        chunk_repo = PgChunkRepo(conn.pg_session_factory)
        metadata_repo = MongoMetadataRepo(conn.mongo_db)
        enrichment_repo = MongoEnrichmentRepo(conn.mongo_db)
        vector_store = QdrantVectorStore(conn.qdrant_client)

        job = await job_repo.get_by_id(uid)
        if job is None:
            click.echo(f"Job {job_id} not found.")
            return

        failed_doc_ids = await job_repo.get_failed_doc_ids(uid)
        if not failed_doc_ids:
            click.echo("No failed documents to retry.")
            return

        coordinator = StoreCoordinator(
            session_factory=conn.pg_session_factory,
            doc_repo=doc_repo,
            chunk_repo=chunk_repo,
            metadata_repo=metadata_repo,
            enrichment_repo=enrichment_repo,
            vector_store=vector_store,
            settings=settings,
        )

        sources: list[str] = []
        for doc_id in failed_doc_ids:
            doc = await doc_repo.get_by_id(doc_id)
            if doc is not None:
                sources.append(doc.source)
                await coordinator.delete_document(doc_id)

        if not sources:
            click.echo("No source paths found for failed documents.")
            return

        unique_sources = list(dict.fromkeys(sources))
        click.echo(f"Retrying {len(unique_sources)} source(s)...")

        registry = create_default_registry()
        chunker = get_chunker(
            config=profile.chunking if profile else None,
            settings=settings,
        )

        pipeline = IngestPipeline(
            registry=registry,
            chunker=chunker,
            coordinator=coordinator,
            doc_repo=doc_repo,
            job_repo=job_repo,
            settings=settings,
        )

        for src in unique_sources:
            report = await pipeline.run(src, profile)
            click.echo(f"  {src}: {report.job.status}")
            if report.errors:
                for err in report.errors:
                    click.echo(f"    - {err.error_type}: {err.message}")

    shutdown_telemetry()


@ingest.command()
@click.option(
    "--confirm",
    is_flag=True,
    help="Skip confirmation prompt.",
)
def reset(confirm: bool) -> None:
    """Clear all data from all stores."""
    if not confirm:
        click.confirm("Delete ALL ingested data?", abort=True)
    asyncio.run(_reset_stores())


async def _reset_stores() -> None:
    from sqlalchemy import text

    from opiko.ingest.db.connections import ConnectionManager

    settings = get_settings()
    async with ConnectionManager(settings) as conn:
        # PostgreSQL: truncate all tables (order matters for FKs)
        async with conn.pg_session_factory() as session:
            await session.execute(
                text(
                    "TRUNCATE TABLE ingest_errors, chunks, documents, "
                    "ingest_jobs, credentials CASCADE",
                ),
            )
            await session.commit()
        click.echo("  PostgreSQL: cleared")

        # MongoDB: drop collections and recreate indexes
        from opiko.ingest.db.mongo_client import ensure_mongo_indexes

        db = conn.mongo_db
        for coll_name in ("document_metadata", "chunk_enrichments"):
            await db.drop_collection(coll_name)
        await ensure_mongo_indexes(db)
        click.echo("  MongoDB: cleared")

        # Qdrant: delete opiko_ collections
        client = conn.qdrant_client
        collections = await client.get_collections()
        deleted = 0
        for coll in collections.collections:
            if coll.name.startswith("opiko_"):
                await client.delete_collection(coll.name)
                deleted += 1
        click.echo(f"  Qdrant: cleared ({deleted} collections)")

    click.echo("Reset complete.")


@ingest.command()
def embed() -> None:
    """Run pending embedding jobs."""
    asyncio.run(_run_embed())


async def _run_embed() -> None:
    from opiko.ingest.db.connections import ConnectionManager
    from opiko.ingest.embeddings.factory import get_embedder
    from opiko.ingest.jobs.embed_job import EmbedJob
    from opiko.ingest.repositories.pg_chunk import PgChunkRepo
    from opiko.ingest.repositories.vector_store import (
        QdrantVectorStore,
    )
    from opiko.shared.logging import setup_logging
    from opiko.shared.telemetry import setup_telemetry, shutdown_telemetry

    settings = get_settings()
    setup_logging(settings.log_level, settings.log_format)
    setup_telemetry(settings)

    async with ConnectionManager(settings) as conn:
        chunk_repo = PgChunkRepo(conn.pg_session_factory)
        vector_store = QdrantVectorStore(conn.qdrant_client)
        embedder = await get_embedder(settings)

        job = EmbedJob(
            embedder=embedder,
            chunk_repo=chunk_repo,
            vector_store=vector_store,
            settings=settings,
        )
        total = await job.run()
        click.echo(f"Embedded {total} chunks")

    shutdown_telemetry()


@ingest.command()
@click.option(
    "--type",
    "enrich_type",
    default=None,
    help="Enrichment type.",
)
@click.option(
    "--force",
    is_flag=True,
    help="Force re-enrichment.",
)
def enrich(enrich_type: str | None, force: bool) -> None:
    """Run pending enrichment jobs."""
    click.echo("Enrichment providers not yet implemented")


@ingest.command()
@click.option(
    "--source",
    required=True,
    help="Directory to watch.",
)
@click.option(
    "--profile",
    default="default",
    help="Source profile name.",
)
def watch(source: str, profile: str) -> None:
    """Watch directory for changes."""
    click.echo("File watching not yet implemented")


@ingest.command()
def validate() -> None:
    """Check all store connections."""
    asyncio.run(_check_health())


@cli.command()
def health() -> None:
    """Health check (PG + Mongo + Vector)."""
    asyncio.run(_check_health())


async def _check_health() -> None:
    from opiko.health import HealthChecker
    from opiko.ingest.db.connections import ConnectionManager

    settings = get_settings()
    async with ConnectionManager(settings) as conn:
        checker = HealthChecker(conn)
        report = await checker.check_all()
        for store in report.stores:
            status = "ok" if store.healthy else "FAIL"
            click.echo(f"  {store.name}: {status} ({store.latency_ms:.0f}ms)")
            if store.error:
                click.echo(f"    Error: {store.error}")
        click.echo(
            f"Overall: {'healthy' if report.overall_healthy else 'UNHEALTHY'}",
        )
