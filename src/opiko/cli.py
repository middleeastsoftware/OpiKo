"""OpiKo CLI — Click-based command interface."""

from __future__ import annotations

import asyncio

import click

from opiko import __version__
from opiko.ingest.db.connections import ConnectionManager
from opiko.shared.config import OpiKoSettings, get_settings
from opiko.shared.credentials import CredentialResolver


def _build_resolver(
    settings: OpiKoSettings,
    conn: ConnectionManager,
) -> CredentialResolver:
    """Create a CredentialResolver with optional DB backend."""
    from opiko.ingest.repositories.pg_credential import PgCredentialRepo

    repo = None
    if settings.credential_encryption_key:
        repo = PgCredentialRepo(
            conn.pg_session_factory,
            settings.credential_encryption_key,
        )
    return CredentialResolver(settings, repo)


_BANNER_ART = r"""
   ____        _ _  __
  / __ \      (_) |/ /
 | |  | |_ __  _| ' / ___
 | |  | | '_ \| |  < / _ \
 | |__| | |_) | | . \ (_) |
  \____/| .__/|_|_|\_\___/
        | |
        |_|
"""


def _format_banner() -> str:
    art = click.style(_BANNER_ART.rstrip(), fg="cyan", bold=True)
    subtitle = click.style(
        f"  Modular RAG System — v{__version__}", fg="bright_black"
    )
    return f"{art}\n{subtitle}\n"


class BannerGroup(click.Group):
    def format_help(self, ctx: click.Context, formatter: click.HelpFormatter) -> None:
        formatter.write(_format_banner())
        super().format_help(ctx, formatter)


@click.group(cls=BannerGroup, invoke_without_command=True)
@click.version_option(package_name="opiko")
@click.pass_context
def cli(ctx: click.Context) -> None:
    """OpiKo — Modular RAG System."""
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())
    else:
        click.echo(_format_banner())


@cli.group()
def ingest() -> None:
    """Document ingestion pipeline."""


@ingest.command()
@click.option("--source", required=False, default=None, help="Source path or URI.")
@click.option(
    "--profile",
    default=None,
    help="Source profile name.",
)
@click.option(
    "--collection",
    default="default",
    help="Logical collection to ingest into.",
)
@click.option(
    "--yes",
    "-y",
    is_flag=True,
    help="Skip confirmation prompts.",
)
def run(
    source: str | None,
    profile: str | None,
    collection: str,
    yes: bool,
) -> None:
    """Run ingest pipeline. Omit --source for interactive file selection."""
    if source is None:
        asyncio.run(_interactive_ingest(profile, collection, yes))
    else:
        asyncio.run(_run_pipeline(source, profile, collection, yes))


async def _run_pipeline(
    source: str,
    profile_name: str | None,
    collection: str = "default",
    skip_confirm: bool = False,
) -> None:
    from collections import Counter
    from pathlib import Path

    from opiko.ingest.db.connections import ConnectionManager
    from opiko.ingest.factories import build_ingest_pipeline
    from opiko.ingest.loaders.registry import create_default_registry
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

    # Directory confirmation
    src_path = Path(source)
    if src_path.is_dir() and not skip_confirm:
        registry = create_default_registry()
        files = [
            f
            for f in sorted(src_path.rglob("*"))
            if f.is_file() and registry.supports(str(f))
        ]
        if not files:
            click.echo("No supported files found in directory.")
            shutdown_telemetry()
            return
        type_counts = Counter(f.suffix.lstrip(".").upper() for f in files)
        summary = ", ".join(
            f"{count} {ext}" for ext, count in sorted(type_counts.items())
        )
        if not click.confirm(
            f"Found {len(files)} supported files ({summary}). Proceed?",
        ):
            shutdown_telemetry()
            return

    async with ConnectionManager(settings) as conn:
        pipeline = await build_ingest_pipeline(conn, settings)
        report = await pipeline.run(source, profile, collection=collection)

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


def _parse_selection(text: str, max_index: int) -> list[int]:
    """Parse user selection like '1,3' or '1-4' or 'all'."""
    text = text.strip().lower()
    if text == "all":
        return list(range(1, max_index + 1))

    indices: list[int] = []
    for part in text.split(","):
        part = part.strip()
        if "-" in part:
            start_s, end_s = part.split("-", 1)
            start, end = int(start_s), int(end_s)
            indices.extend(range(start, end + 1))
        else:
            indices.append(int(part))

    return [i for i in indices if 1 <= i <= max_index]


def _format_size(size_bytes: int) -> str:
    """Format bytes to human-readable size."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


async def _interactive_ingest(
    profile_name: str | None,
    collection: str = "default",
    skip_confirm: bool = False,
) -> None:
    from pathlib import Path

    from opiko.ingest.db.connections import ConnectionManager
    from opiko.ingest.factories import build_ingest_pipeline
    from opiko.ingest.loaders.registry import create_default_registry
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
            click.echo(f"Warning: profile '{profile_name}' not found")

    registry = create_default_registry()

    # Scan directories for supported files
    scan_dirs = [Path.cwd()]
    for name in ("Downloads", "Desktop"):
        candidate = Path.home() / name
        if candidate.is_dir():
            scan_dirs.append(candidate)

    click.echo("\nScanning for supported files...")
    found_files: list[Path] = []
    for scan_dir in scan_dirs:
        for child in sorted(scan_dir.iterdir()):
            if child.is_file() and registry.supports(str(child)):
                found_files.append(child)

    if not found_files:
        click.echo("No supported files found.")
        shutdown_telemetry()
        return

    click.echo("")
    for i, f in enumerate(found_files, 1):
        size = _format_size(f.stat().st_size)
        click.echo(f"  [{i}] {f.name:30s} ({size:>8s})  {f}")

    selection_text = click.prompt(
        "\nSelect files (e.g. 1,3 or 1-4 or all)",
        type=str,
    )
    selected = _parse_selection(selection_text, len(found_files))
    if not selected:
        click.echo("No valid selection.")
        shutdown_telemetry()
        return

    selected_files = [found_files[i - 1] for i in selected]

    if not skip_confirm and not click.confirm(
        f"Ingest {len(selected_files)} file(s)?",
    ):
        shutdown_telemetry()
        return

    async with ConnectionManager(settings) as conn:
        pipeline = await build_ingest_pipeline(conn, settings)
        for f in selected_files:
            report = await pipeline.run(
                str(f),
                profile,
                collection=collection,
            )
            click.echo(
                f"  {f.name}: {report.job.status} "
                f"(ok={report.job.succeeded} fail={report.job.failed})",
            )
            if report.errors:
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
                f"{'JOB ID':36s}  {'STATUS':10s}  {'COLL':10s}  "
                f"{'DOCS':>4s}  {'OK':>4s}  {'FAIL':>4s}  "
                f"{'SKIP':>4s}  {'STARTED':19s}  {'DURATION':>8s}",
            )
            for j in jobs:
                started = j.started_at.strftime("%Y-%m-%d %H:%M:%S")
                dur = f"{j.duration_seconds:.1f}s" if j.duration_seconds else "-"
                coll = j.collection or "-"
                click.echo(
                    f"{j.id!s:36s}  {j.status:10s}  "
                    f"{coll:10s}  {j.total_docs:4d}  "
                    f"{j.succeeded:4d}  {j.failed:4d}  "
                    f"{j.skipped:4d}  {started:19s}  {dur:>8s}",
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
            click.echo(f"Collection:{job.collection or '-'}")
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

    from opiko.ingest.db.connections import ConnectionManager
    from opiko.ingest.factories import build_ingest_pipeline
    from opiko.ingest.repositories.pg_document import PgDocumentRepo
    from opiko.ingest.repositories.pg_job import PgJobRepo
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

        job = await job_repo.get_by_id(uid)
        if job is None:
            click.echo(f"Job {job_id} not found.")
            return

        failed_doc_ids = await job_repo.get_failed_doc_ids(uid)
        if not failed_doc_ids:
            click.echo("No failed documents to retry.")
            return

        pipeline = await build_ingest_pipeline(conn, settings)

        sources: list[str] = []
        for doc_id in failed_doc_ids:
            doc = await doc_repo.get_by_id(doc_id)
            if doc is not None:
                sources.append(doc.source)
                await pipeline._coordinator.delete_document(doc_id)

        if not sources:
            click.echo("No source paths found for failed documents.")
            return

        unique_sources = list(dict.fromkeys(sources))
        click.echo(f"Retrying {len(unique_sources)} source(s)...")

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
                    "ingest_jobs, search_logs CASCADE",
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
        resolver = _build_resolver(settings, conn)
        chunk_repo = PgChunkRepo(conn.pg_session_factory)
        vector_store = QdrantVectorStore(conn.qdrant_client)
        embedder = await get_embedder(settings, resolver=resolver)

        from opiko.ingest.repositories.pg_document import (
            PgDocumentRepo,
        )

        doc_repo = PgDocumentRepo(conn.pg_session_factory)

        job = EmbedJob(
            embedder=embedder,
            chunk_repo=chunk_repo,
            vector_store=vector_store,
            settings=settings,
            doc_repo=doc_repo,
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
    asyncio.run(_run_enrich(enrich_type, force))


async def _run_enrich(
    enrich_type: str | None,
    force: bool,
) -> None:
    from opiko.ingest.db.connections import ConnectionManager
    from opiko.ingest.enrichment.scheduler import get_enrichers
    from opiko.ingest.jobs.enrich_job import EnrichJob
    from opiko.ingest.repositories.mongo_enrichment import (
        MongoEnrichmentRepo,
    )
    from opiko.ingest.repositories.pg_chunk import PgChunkRepo
    from opiko.shared.logging import setup_logging
    from opiko.shared.telemetry import setup_telemetry, shutdown_telemetry

    settings = get_settings()
    setup_logging(settings.log_level, settings.log_format)
    setup_telemetry(settings)

    async with ConnectionManager(settings) as conn:
        resolver = _build_resolver(settings, conn)
        enrichers = await get_enrichers(
            settings,
            enrich_type=enrich_type,
            resolver=resolver,
        )
        if not enrichers:
            click.echo("No enrichers configured.")
            shutdown_telemetry()
            return

        chunk_repo = PgChunkRepo(conn.pg_session_factory)
        enrichment_repo = MongoEnrichmentRepo(conn.mongo_db)

        job = EnrichJob(
            enrichers=enrichers,
            chunk_repo=chunk_repo,
            enrichment_repo=enrichment_repo,
            settings=settings,
        )
        total = await job.run(force=force)
        click.echo(f"Enriched {total} chunks")

    shutdown_telemetry()


@ingest.command()
@click.option(
    "--source",
    required=True,
    help="Directory to watch.",
)
@click.option(
    "--profile",
    default=None,
    help="Source profile name.",
)
@click.option(
    "--collection",
    default="default",
    help="Logical collection to ingest into.",
)
@click.option(
    "--no-initial-scan",
    is_flag=True,
    help="Skip initial directory scan.",
)
def watch(
    source: str,
    profile: str | None,
    collection: str,
    no_initial_scan: bool,
) -> None:
    """Watch directory for changes."""
    asyncio.run(_run_watcher(source, profile, collection, no_initial_scan))


async def _run_watcher(
    source: str,
    profile_name: str | None,
    collection: str = "default",
    no_initial_scan: bool = False,
) -> None:
    import signal

    from opiko.ingest.db.connections import ConnectionManager
    from opiko.ingest.factories import build_ingest_pipeline
    from opiko.ingest.loaders.registry import create_default_registry
    from opiko.ingest.repositories.pg_document import PgDocumentRepo
    from opiko.ingest.tracker import ChangeTracker
    from opiko.ingest.watcher import FileWatcher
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
        pipeline = await build_ingest_pipeline(conn, settings)
        doc_repo = PgDocumentRepo(conn.pg_session_factory)
        registry = create_default_registry()

        tracker = ChangeTracker(
            doc_repo=doc_repo,
            registry=registry,
        )

        watcher = FileWatcher(
            watch_dir=source,
            pipeline=pipeline,
            coordinator=pipeline._coordinator,
            doc_repo=doc_repo,
            tracker=tracker,
            registry=registry,
            profile=profile,
            settings=settings,
            collection=collection,
        )

        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(
                sig,
                lambda: asyncio.ensure_future(watcher.stop()),
            )

        click.echo(f"Watching {source} for changes (Ctrl+C to stop)...")
        await watcher.start(
            initial_scan=not no_initial_scan,
        )

    shutdown_telemetry()


@cli.group()
def retrieve() -> None:
    """Vector search and retrieval."""


@retrieve.command()
@click.argument("query_text")
@click.option("--top-k", default=None, type=int, help="Max results.")
@click.option("--threshold", default=None, type=float, help="Min score.")
@click.option("--collection", default=None, help="Collection to search (omit for all).")
@click.option("--filter-source", default=None, help="Filter by source.")
@click.option("--filter-type", default=None, help="Filter by file type.")
def search(
    query_text: str,
    top_k: int | None,
    threshold: float | None,
    collection: str | None,
    filter_source: str | None,
    filter_type: str | None,
) -> None:
    """Search indexed documents."""
    asyncio.run(
        _run_search(
            query_text,
            top_k,
            threshold,
            collection,
            filter_source,
            filter_type,
        )
    )


async def _run_search(
    query_text: str,
    top_k: int | None,
    threshold: float | None,
    collection: str | None,
    filter_source: str | None,
    filter_type: str | None,
) -> None:
    from opiko.ingest.db.connections import ConnectionManager
    from opiko.ingest.repositories.mongo_enrichment import MongoEnrichmentRepo
    from opiko.ingest.repositories.mongo_metadata import MongoMetadataRepo
    from opiko.ingest.repositories.pg_chunk import PgChunkRepo
    from opiko.ingest.repositories.pg_document import PgDocumentRepo
    from opiko.ingest.repositories.vector_store import QdrantVectorStore
    from opiko.retrieve.embeddings import get_query_embedder
    from opiko.retrieve.engine import SearchEngine
    from opiko.retrieve.filters import FilterBuilder
    from opiko.retrieve.hydrator import ResultHydrator
    from opiko.retrieve.logger import SearchLogger
    from opiko.retrieve.models import SearchFilters, SearchQuery
    from opiko.retrieve.repository import PgSearchLogRepo
    from opiko.shared.logging import setup_logging
    from opiko.shared.telemetry import setup_telemetry, shutdown_telemetry

    settings = get_settings()
    setup_logging(settings.log_level, settings.log_format)
    setup_telemetry(settings)

    filters = None
    if filter_source or filter_type:
        filters = SearchFilters(
            source=filter_source,
            file_type=filter_type,
        )

    query = SearchQuery(
        text=query_text,
        top_k=top_k,
        score_threshold=threshold,
        collection=collection,
        filters=filters,
    )

    async with ConnectionManager(settings) as conn:
        resolver = _build_resolver(settings, conn)
        doc_repo = PgDocumentRepo(conn.pg_session_factory)
        chunk_repo = PgChunkRepo(conn.pg_session_factory)
        metadata_repo = MongoMetadataRepo(conn.mongo_db)
        enrichment_repo = MongoEnrichmentRepo(conn.mongo_db)
        vector_store = QdrantVectorStore(conn.qdrant_client)
        log_repo = PgSearchLogRepo(conn.pg_session_factory)

        embedder = await get_query_embedder(settings, resolver=resolver)
        filter_builder = FilterBuilder(doc_repo, metadata_repo)
        hydrator = ResultHydrator(chunk_repo, enrichment_repo, settings=settings)
        search_logger = SearchLogger(log_repo)

        engine = SearchEngine(
            embedder=embedder,
            vector_store=vector_store,
            filter_builder=filter_builder,
            hydrator=hydrator,
            search_logger=search_logger,
            settings=settings,
        )

        response = await engine.search(query)

        click.echo(
            f"Found {response.total_results} results "
            f"in {response.latency_ms:.1f}ms "
            f"(collection: {response.collection})",
        )
        for i, r in enumerate(response.results, 1):
            click.echo(f"\n--- Result {i} (score: {r.score:.4f}) ---")
            click.echo(f"Source: {r.source}  Type: {r.file_type}")
            if r.section_title:
                click.echo(f"Section: {r.section_title}")
            click.echo(f"Chunk: {r.chunk_id} (index {r.chunk_index})")
            preview = r.content[:200]
            if len(r.content) > 200:
                preview += "..."
            click.echo(preview)
            if r.summary:
                click.echo(f"Summary: {r.summary}")

    shutdown_telemetry()


@retrieve.command()
@click.option("--limit", default=20, type=int, help="Max entries.")
def history(limit: int) -> None:
    """Show recent search history."""
    asyncio.run(_show_history(limit))


async def _show_history(limit: int) -> None:
    from opiko.ingest.db.connections import ConnectionManager
    from opiko.retrieve.repository import PgSearchLogRepo

    settings = get_settings()
    async with ConnectionManager(settings) as conn:
        log_repo = PgSearchLogRepo(conn.pg_session_factory)
        logs = await log_repo.list(limit=limit)

        if not logs:
            click.echo("No search history found.")
            return

        click.echo(
            f"{'QUERY ID':36s}  {'QUERY':30s}  "
            f"{'RESULTS':>7s}  {'LATENCY':>8s}  {'TIME':19s}",
        )
        for entry in logs:
            query_text = entry.query_text[:27]
            if len(entry.query_text) > 27:
                query_text += "..."
            latency = f"{entry.latency_ms:.1f}ms" if entry.latency_ms else "-"
            created = entry.created_at.strftime("%Y-%m-%d %H:%M:%S")
            click.echo(
                f"{entry.query_id!s:36s}  {query_text:30s}  "
                f"{entry.results_count:7d}  {latency:>8s}  {created:19s}",
            )


@cli.group()
def evaluate() -> None:
    """RAG response quality evaluation."""


@evaluate.command("run")
@click.option("--query", required=True, help="Query text.")
@click.option("--answer", required=True, help="Answer text.")
@click.option(
    "--context-file",
    required=True,
    type=click.Path(exists=True),
    help="JSON file with context chunks.",
)
def eval_run(query: str, answer: str, context_file: str) -> None:
    """Run a single evaluation."""
    asyncio.run(_eval_run(query, answer, context_file))


async def _eval_run(query: str, answer: str, context_file: str) -> None:
    import json
    from pathlib import Path

    from opiko.evaluate.engine import EvalEngine
    from opiko.evaluate.feedback import FeedbackAnalyzer
    from opiko.evaluate.judge import JudgeLLM
    from opiko.evaluate.logger import EvalLogger
    from opiko.evaluate.metrics.citation import CitationAccuracyMetric
    from opiko.evaluate.metrics.ragas_adapter import RagasAdapter
    from opiko.evaluate.models import EvalChunk, EvalRequest
    from opiko.evaluate.repository import PgEvalLogRepo
    from opiko.generate.llm import get_llm_client
    from opiko.ingest.db.connections import ConnectionManager
    from opiko.shared.logging import setup_logging
    from opiko.shared.telemetry import setup_telemetry, shutdown_telemetry

    settings = get_settings()
    setup_logging(settings.log_level, settings.log_format)
    setup_telemetry(settings)

    raw = json.loads(Path(context_file).read_text())
    chunks = [EvalChunk(**c) for c in raw]
    request = EvalRequest(query_text=query, answer=answer, context_chunks=chunks)

    async with ConnectionManager(settings) as conn:
        resolver = _build_resolver(settings, conn)
        judge_client = await get_llm_client(
            settings.evaluate_judge_model,
            settings,
            temperature=0.0,
            resolver=resolver,
        )
        judge = JudgeLLM(judge_client)
        ragas = RagasAdapter(judge)
        citation = CitationAccuracyMetric(judge)
        feedback = FeedbackAnalyzer(settings)
        repo = PgEvalLogRepo(conn.pg_session_factory)
        eval_logger = EvalLogger(repo)

        engine = EvalEngine(
            ragas=ragas,
            citation_metric=citation,
            feedback_analyzer=feedback,
            logger=eval_logger,
            settings=settings,
        )
        result = await engine.evaluate(request)

        click.echo(f"\n{'Metric':<25s} {'Score':>6s}")
        click.echo("-" * 33)
        click.echo(f"{'Faithfulness':<25s} {result.faithfulness:6.3f}")
        click.echo(f"{'Answer Relevancy':<25s} {result.answer_relevancy:6.3f}")
        click.echo(f"{'Context Precision':<25s} {result.context_precision:6.3f}")
        click.echo(f"{'Context Recall':<25s} {result.context_recall:6.3f}")
        click.echo(f"{'Hallucination':<25s} {result.hallucination:6.3f}")
        click.echo(f"{'Citation Accuracy':<25s} {result.citation_accuracy:6.3f}")
        click.echo("-" * 33)
        click.echo(f"{'OVERALL':<25s} {result.overall_score:6.3f}")
        click.echo(f"\nLatency: {result.latency_ms:.1f}ms")
        if result.feedback_target:
            click.echo(
                f"Feedback: {result.feedback_target} — {result.feedback_reason}",
            )

    shutdown_telemetry()


@evaluate.command("batch")
@click.option(
    "--input",
    "input_path",
    required=True,
    type=click.Path(exists=True),
    help="JSONL file with eval requests.",
)
def eval_batch(input_path: str) -> None:
    """Run batch evaluation."""
    asyncio.run(_eval_batch(input_path))


async def _eval_batch(input_path: str) -> None:
    import json
    from pathlib import Path

    from opiko.evaluate.engine import EvalEngine
    from opiko.evaluate.feedback import FeedbackAnalyzer
    from opiko.evaluate.judge import JudgeLLM
    from opiko.evaluate.logger import EvalLogger
    from opiko.evaluate.metrics.citation import CitationAccuracyMetric
    from opiko.evaluate.metrics.ragas_adapter import RagasAdapter
    from opiko.evaluate.models import EvalRequest
    from opiko.evaluate.repository import PgEvalLogRepo
    from opiko.generate.llm import get_llm_client
    from opiko.ingest.db.connections import ConnectionManager
    from opiko.shared.logging import setup_logging
    from opiko.shared.telemetry import setup_telemetry, shutdown_telemetry

    settings = get_settings()
    setup_logging(settings.log_level, settings.log_format)
    setup_telemetry(settings)

    lines = Path(input_path).read_text().strip().split("\n")
    requests = [EvalRequest(**json.loads(line)) for line in lines]

    async with ConnectionManager(settings) as conn:
        resolver = _build_resolver(settings, conn)
        judge_client = await get_llm_client(
            settings.evaluate_judge_model,
            settings,
            temperature=0.0,
            resolver=resolver,
        )
        judge = JudgeLLM(judge_client)
        ragas = RagasAdapter(judge)
        citation = CitationAccuracyMetric(judge)
        feedback = FeedbackAnalyzer(settings)
        repo = PgEvalLogRepo(conn.pg_session_factory)
        eval_logger = EvalLogger(repo)

        engine = EvalEngine(
            ragas=ragas,
            citation_metric=citation,
            feedback_analyzer=feedback,
            logger=eval_logger,
            settings=settings,
        )
        batch = await engine.evaluate_batch(requests)

        click.echo(f"\n{'Metric':<25s} {'Average':>8s}")
        click.echo("-" * 35)
        click.echo(f"{'Faithfulness':<25s} {batch.summary.avg_faithfulness:8.3f}")
        click.echo(
            f"{'Answer Relevancy':<25s} {batch.summary.avg_answer_relevancy:8.3f}"
        )
        click.echo(
            f"{'Context Precision':<25s} {batch.summary.avg_context_precision:8.3f}"
        )
        click.echo(f"{'Context Recall':<25s} {batch.summary.avg_context_recall:8.3f}")
        click.echo(f"{'Hallucination':<25s} {batch.summary.avg_hallucination:8.3f}")
        click.echo(
            f"{'Citation Accuracy':<25s} {batch.summary.avg_citation_accuracy:8.3f}"
        )
        click.echo(f"{'Overall':<25s} {batch.summary.avg_overall_score:8.3f}")
        click.echo("-" * 35)
        click.echo(
            f"Total: {batch.summary.total}  "
            f"Below threshold: {batch.summary.below_threshold_count}",
        )

    shutdown_telemetry()


@evaluate.command("history")
@click.option("--limit", default=20, type=int, help="Max entries.")
def eval_history(limit: int) -> None:
    """Show recent evaluation history."""
    asyncio.run(_eval_history(limit))


async def _eval_history(limit: int) -> None:
    from opiko.evaluate.repository import PgEvalLogRepo
    from opiko.ingest.db.connections import ConnectionManager

    settings = get_settings()
    async with ConnectionManager(settings) as conn:
        repo = PgEvalLogRepo(conn.pg_session_factory)
        logs = await repo.list(limit=limit)

        if not logs:
            click.echo("No evaluation history found.")
            return

        click.echo(
            f"{'ID':36s}  {'QUERY':60s}  {'SCORE':>6s}  {'TARGET':>10s}  {'TIME':19s}",
        )
        for entry in logs:
            q = entry.query_text[:57]
            if len(entry.query_text) > 57:
                q += "..."
            target = entry.feedback_target or "-"
            created = entry.created_at.strftime("%Y-%m-%d %H:%M:%S")
            click.echo(
                f"{entry.id!s:36s}  {q:60s}  "
                f"{entry.overall_score:6.3f}  {target:>10s}  {created:19s}",
            )


@evaluate.command("summary")
@click.option("--days", default=7, type=int, help="Number of days.")
def eval_summary(days: int) -> None:
    """Show evaluation summary statistics."""
    asyncio.run(_eval_summary(days))


async def _eval_summary(days: int) -> None:
    from opiko.evaluate.repository import PgEvalLogRepo
    from opiko.ingest.db.connections import ConnectionManager

    settings = get_settings()
    async with ConnectionManager(settings) as conn:
        repo = PgEvalLogRepo(conn.pg_session_factory)
        summary = await repo.get_summary(days=days)

        click.echo(f"\nEvaluation Summary (last {days} days)")
        click.echo(f"Total evaluations: {summary.total}")
        if summary.total == 0:
            click.echo("No evaluations found.")
            return

        click.echo(f"\n{'Metric':<25s} {'Average':>8s}")
        click.echo("-" * 35)
        click.echo(f"{'Faithfulness':<25s} {summary.avg_faithfulness:8.3f}")
        click.echo(f"{'Answer Relevancy':<25s} {summary.avg_answer_relevancy:8.3f}")
        click.echo(f"{'Context Precision':<25s} {summary.avg_context_precision:8.3f}")
        click.echo(f"{'Context Recall':<25s} {summary.avg_context_recall:8.3f}")
        click.echo(f"{'Hallucination':<25s} {summary.avg_hallucination:8.3f}")
        click.echo(f"{'Citation Accuracy':<25s} {summary.avg_citation_accuracy:8.3f}")
        click.echo(f"{'Overall':<25s} {summary.avg_overall_score:8.3f}")
        click.echo(f"\nBelow threshold: {summary.below_threshold_count}")


@evaluate.command("feedback")
@click.option("--limit", default=20, type=int, help="Max entries.")
def eval_feedback(limit: int) -> None:
    """Show recent feedback actions."""
    asyncio.run(_eval_feedback(limit))


async def _eval_feedback(limit: int) -> None:
    from opiko.evaluate.repository import PgEvalLogRepo
    from opiko.ingest.db.connections import ConnectionManager

    settings = get_settings()
    async with ConnectionManager(settings) as conn:
        repo = PgEvalLogRepo(conn.pg_session_factory)
        logs = await repo.get_feedback_actions(limit=limit)

        if not logs:
            click.echo("No feedback actions found.")
            return

        click.echo(
            f"{'QUERY':60s}  {'TARGET':>10s}  "
            f"{'REASON':40s}  {'SCORE':>6s}  {'TIME':19s}",
        )
        for entry in logs:
            q = entry.query_text[:57]
            if len(entry.query_text) > 57:
                q += "..."
            reason = (entry.feedback_reason or "")[:37]
            if len(entry.feedback_reason or "") > 37:
                reason += "..."
            created = entry.created_at.strftime("%Y-%m-%d %H:%M:%S")
            click.echo(
                f"{q:60s}  {entry.feedback_target or '-':>10s}  "
                f"{reason:40s}  {entry.overall_score:6.3f}  {created:19s}",
            )


@cli.command()
@click.option("--host", default="0.0.0.0", help="Bind host.")
@click.option("--port", default=4321, type=int, help="Bind port.")
@click.option("--reload", is_flag=True, help="Enable auto-reload.")
def serve(host: str, port: int, reload: bool) -> None:
    """Start the OpiKo API server."""
    import uvicorn

    uvicorn.run(
        "opiko.api.app:create_app",
        factory=True,
        host=host,
        port=port,
        reload=reload,
        # Standard asyncio loop (not uvloop): RAGAS calls nest_asyncio.apply()
        # at import time, which cannot patch uvloop. See evaluate/ragas_adapter.
        loop="asyncio",
    )


@cli.command("mcp-serve")
@click.option(
    "--transport",
    default="stdio",
    type=click.Choice(["stdio", "sse"]),
    help="MCP transport: stdio (Claude Desktop) or sse (HTTP).",
)
@click.option("--host", default="0.0.0.0", help="SSE host.")
@click.option("--port", default=8001, type=int, help="SSE port.")
def mcp_serve(transport: str, host: str, port: int) -> None:
    """Start OpiKo MCP server for AI agent integration.

    STDIO transport (default) for Claude Desktop integration.
    SSE transport for HTTP-based MCP clients.
    """
    # Import here to register all tools and resources
    import opiko.mcp.resources
    import opiko.mcp.tools
    from opiko.mcp.server import mcp as mcp_server

    if transport == "stdio":
        mcp_server.run(transport="stdio")
    else:
        mcp_server.run(transport="sse", host=host, port=port)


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
