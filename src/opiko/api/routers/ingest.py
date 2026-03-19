"""Ingest API endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile

from opiko.api.deps import (
    ConnDep,
    SettingsDep,
    get_embed_job,
    get_enrich_job,
    get_ingest_pipeline,
    get_upload_handler,
)
from opiko.api.schemas import (
    BatchUploadResponse,
    CountResponse,
    DocumentDetail,
    DocumentSummary,
    EnrichRequest,
    ErrorResponse,
    IngestReportResponse,
    IngestRunRequest,
    JobDetail,
    JobSummary,
    ResetRequest,
    ResetResponse,
    RetryResponse,
    UploadResponse,
)

router = APIRouter()

PipelineDep = Annotated[Any, Depends(get_ingest_pipeline)]
UploadHandlerDep = Annotated[Any, Depends(get_upload_handler)]
EmbedJobDep = Annotated[Any, Depends(get_embed_job)]
EnrichJobDep = Annotated[Any, Depends(get_enrich_job)]


@router.post(
    "/run",
    response_model=IngestReportResponse,
    summary="Run ingest pipeline",
    description=(
        "Discover, load, chunk, and store documents from the given source "
        "path or URL.\n\n"
        "Documents are placed in the specified `collection` (defaults to "
        '`"default"`). Deduplication is scoped per-collection: the same file '
        "can exist in different collections.\n\n"
        "Optionally apply a named source profile for custom chunking and "
        "enrichment settings. Returns a job report with status and any errors."
    ),
    responses={422: {"model": ErrorResponse, "description": "Validation error."}},
)
async def ingest_run(
    body: IngestRunRequest,
    pipeline: PipelineDep,
) -> IngestReportResponse:
    """Run the ingest pipeline on a source."""
    from opiko.shared.profiles import load_profile

    profile = None
    if body.profile:
        profile = load_profile(body.profile)

    report = await pipeline.run(body.source, profile, collection=body.collection)
    return IngestReportResponse(**report.model_dump())


@router.post(
    "/upload",
    response_model=UploadResponse,
    summary="Upload and ingest a file",
    description=(
        "Upload a single file via multipart form data. "
        "The file is validated, saved temporarily, ingested through the "
        "pipeline, and the temp file is cleaned up."
    ),
    responses={
        400: {"model": ErrorResponse, "description": "Invalid file type or size."},
    },
)
async def upload_file(
    handler: UploadHandlerDep,
    file: Annotated[UploadFile, File(...)],
    collection: Annotated[str, Form()] = "default",
    profile: Annotated[str | None, Form()] = None,
) -> UploadResponse:
    """Upload and ingest a single file."""
    from opiko.shared.profiles import load_profile

    content = await file.read()
    filename = file.filename or "unknown"

    source_profile = None
    if profile:
        source_profile = load_profile(profile)

    report = await handler.handle_upload(
        filename,
        content,
        collection=collection,
        profile=source_profile,
    )
    return UploadResponse(
        report=IngestReportResponse(**report.model_dump()),
        original_filename=filename,
        file_size_bytes=len(content),
    )


@router.post(
    "/upload-batch",
    response_model=BatchUploadResponse,
    summary="Upload and ingest multiple files",
    description=(
        "Upload multiple files via multipart form data. "
        "Each file is processed sequentially. Partial failure is reported."
    ),
    responses={
        400: {"model": ErrorResponse, "description": "Invalid file type or size."},
    },
)
async def upload_batch(
    handler: UploadHandlerDep,
    files: Annotated[list[UploadFile], File(...)],
    collection: Annotated[str, Form()] = "default",
    profile: Annotated[str | None, Form()] = None,
) -> BatchUploadResponse:
    """Upload and ingest multiple files."""
    from opiko.shared.profiles import load_profile

    source_profile = None
    if profile:
        source_profile = load_profile(profile)

    results: list[UploadResponse] = []
    failed = 0
    for f in files:
        content = await f.read()
        filename = f.filename or "unknown"
        try:
            report = await handler.handle_upload(
                filename,
                content,
                collection=collection,
                profile=source_profile,
            )
            results.append(
                UploadResponse(
                    report=IngestReportResponse(**report.model_dump()),
                    original_filename=filename,
                    file_size_bytes=len(content),
                ),
            )
        except Exception:
            failed += 1

    return BatchUploadResponse(
        total_files=len(files),
        succeeded=len(results),
        failed=failed,
        results=results,
    )


@router.get(
    "/jobs",
    response_model=list[JobSummary],
    summary="List ingest jobs",
    description="Retrieve a paginated list of ingest jobs, most recent first.",
)
async def list_jobs(
    conn: ConnDep,
    limit: Annotated[
        int, Query(ge=1, le=100, description="Maximum number of jobs to return.")
    ] = 20,
    offset: Annotated[int, Query(ge=0, description="Number of jobs to skip.")] = 0,
) -> list[JobSummary]:
    """List ingest jobs with pagination."""
    from opiko.ingest.repositories.pg_job import PgJobRepo

    job_repo = PgJobRepo(conn.pg_session_factory)
    jobs = await job_repo.list(limit=limit, offset=offset)
    return [JobSummary(**j.model_dump()) for j in jobs]


@router.get(
    "/jobs/{job_id}",
    response_model=JobDetail,
    summary="Get ingest job details",
    description="Retrieve a single ingest job with all associated error records.",
    responses={404: {"model": ErrorResponse, "description": "Job not found."}},
)
async def get_job(
    job_id: uuid.UUID,
    conn: ConnDep,
) -> JobDetail:
    """Get a single ingest job with its errors."""
    from opiko.ingest.repositories.pg_job import PgJobRepo

    job_repo = PgJobRepo(conn.pg_session_factory)
    job = await job_repo.get_by_id(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    errors = await job_repo.get_errors(job_id)
    return JobDetail(
        job=JobSummary(**job.model_dump()),
        errors=[e.model_dump() for e in errors],
    )


@router.post(
    "/jobs/{job_id}/retry",
    response_model=RetryResponse,
    summary="Retry failed documents",
    description=(
        "Re-ingest all documents that failed in the given job.\n\n"
        "Failed documents are deleted from all stores and re-ingested "
        "from their original sources."
    ),
    responses={404: {"model": ErrorResponse, "description": "Job not found."}},
)
async def retry_job(
    job_id: uuid.UUID,
    conn: ConnDep,
    settings: SettingsDep,
) -> RetryResponse:
    """Retry failed documents from a job."""
    from opiko.ingest.factories import build_ingest_pipeline
    from opiko.ingest.repositories.pg_document import PgDocumentRepo
    from opiko.ingest.repositories.pg_job import PgJobRepo

    job_repo = PgJobRepo(conn.pg_session_factory)
    job = await job_repo.get_by_id(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    failed_doc_ids = await job_repo.get_failed_doc_ids(job_id)
    if not failed_doc_ids:
        return RetryResponse(message="No failed documents to retry", reports=[])

    pipeline = await build_ingest_pipeline(conn, settings)
    doc_repo = PgDocumentRepo(conn.pg_session_factory)

    sources: list[str] = []
    for doc_id in failed_doc_ids:
        doc = await doc_repo.get_by_id(doc_id)
        if doc is not None:
            sources.append(doc.source)
            await pipeline._coordinator.delete_document(doc_id)

    unique_sources = list(dict.fromkeys(sources))

    reports = []
    for src in unique_sources:
        report = await pipeline.run(src)
        reports.append(IngestReportResponse(**report.model_dump()))

    return RetryResponse(
        message=f"Retried {len(unique_sources)} source(s)",
        reports=reports,
    )


@router.post(
    "/embed",
    response_model=CountResponse,
    summary="Run pending embeddings",
    description=(
        "Process all chunks with pending embedding status.\n\n"
        "Chunks are embedded in batches and stored in the Qdrant vector store."
    ),
    responses={
        500: {
            "model": ErrorResponse,
            "description": "Embedding provider error.",
        },
    },
)
async def run_embed(
    job: EmbedJobDep,
) -> CountResponse:
    """Run pending embedding jobs."""
    total = await job.run()
    return CountResponse(count=total)


@router.post(
    "/enrich",
    response_model=CountResponse,
    summary="Run pending enrichments",
    description=(
        "Process chunks through configured enrichers (summary, entities, keywords).\n\n"
        "Use `type` to run a specific enricher, or omit to run all. "
        "Set `force=true` to re-enrich already-enriched chunks."
    ),
    responses={422: {"model": ErrorResponse, "description": "Validation error."}},
)
async def run_enrich(
    body: EnrichRequest,
    conn: ConnDep,
    settings: SettingsDep,
) -> CountResponse:
    """Run pending enrichment jobs."""
    from opiko.ingest.enrichment.scheduler import get_enrichers
    from opiko.ingest.jobs.enrich_job import EnrichJob
    from opiko.ingest.repositories.mongo_enrichment import MongoEnrichmentRepo
    from opiko.ingest.repositories.pg_chunk import PgChunkRepo

    enrichers = await get_enrichers(settings, enrich_type=body.type)
    if not enrichers:
        return CountResponse(count=0)

    chunk_repo = PgChunkRepo(conn.pg_session_factory)
    enrichment_repo = MongoEnrichmentRepo(conn.mongo_db)
    enrich_job = EnrichJob(
        enrichers=enrichers,
        chunk_repo=chunk_repo,
        enrichment_repo=enrichment_repo,
        settings=settings,
    )
    total = await enrich_job.run(force=body.force)
    return CountResponse(count=total)


@router.post(
    "/reset",
    response_model=ResetResponse,
    summary="Reset all stores",
    description=(
        "**Destructive operation.** Truncates all data from PostgreSQL, "
        "MongoDB, and Qdrant.\n\n"
        'Requires `{"confirm": true}` in the request body as a safety guard.'
    ),
    responses={
        400: {
            "model": ErrorResponse,
            "description": "Confirmation not provided.",
        },
    },
)
async def reset_stores(
    body: ResetRequest,
    conn: ConnDep,
) -> ResetResponse:
    """Truncate all stores. Requires {"confirm": true}."""
    if not body.confirm:
        raise HTTPException(
            status_code=400,
            detail="Set confirm=true to proceed",
        )

    from sqlalchemy import text

    from opiko.ingest.db.mongo_client import ensure_mongo_indexes

    # PostgreSQL
    async with conn.pg_session_factory() as session:
        await session.execute(
            text(
                "TRUNCATE TABLE ingest_errors, chunks, documents, "
                "ingest_jobs, search_logs CASCADE",
            ),
        )
        await session.commit()

    # MongoDB
    db = conn.mongo_db
    for coll_name in ("document_metadata", "chunk_enrichments"):
        await db.drop_collection(coll_name)
    await ensure_mongo_indexes(db)

    # Qdrant
    client = conn.qdrant_client
    collections = await client.get_collections()
    deleted = 0
    for coll in collections.collections:
        if coll.name.startswith("opiko_"):
            await client.delete_collection(coll.name)
            deleted += 1

    return ResetResponse(
        message="Reset complete",
        qdrant_collections_deleted=deleted,
    )


@router.get(
    "/documents",
    response_model=list[DocumentSummary],
    summary="List documents",
    description=(
        "Retrieve a paginated list of documents with optional "
        "status and collection filtering."
    ),
    responses={
        400: {
            "model": ErrorResponse,
            "description": "Invalid status filter value.",
        },
    },
)
async def list_documents(
    conn: ConnDep,
    limit: Annotated[
        int,
        Query(ge=1, le=100, description="Maximum number of documents to return."),
    ] = 50,
    offset: Annotated[int, Query(ge=0, description="Number of documents to skip.")] = 0,
    status: Annotated[
        str | None,
        Query(
            description=(
                "Filter by document status. "
                "Values: pending, loading, chunking, enriching, "
                "embedding, storing, completed, failed."
            ),
        ),
    ] = None,
    collection: Annotated[
        str | None,
        Query(description="Filter by logical collection."),
    ] = None,
) -> list[DocumentSummary]:
    """List documents with optional status filter."""
    from opiko.ingest.db.pg_models import DocumentStatus
    from opiko.ingest.repositories.pg_document import PgDocumentRepo

    doc_repo = PgDocumentRepo(conn.pg_session_factory)

    status_filter = None
    if status is not None:
        try:
            status_filter = DocumentStatus(status)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid status: {status}",
            ) from exc

    docs = await doc_repo.list(
        limit=limit,
        offset=offset,
        status=status_filter,
        collection=collection,
    )
    return [DocumentSummary(**d.model_dump()) for d in docs]


@router.get(
    "/documents/{doc_id}",
    response_model=DocumentDetail,
    summary="Get document details",
    description="Retrieve a document with all its chunks.",
    responses={404: {"model": ErrorResponse, "description": "Document not found."}},
)
async def get_document(
    doc_id: uuid.UUID,
    conn: ConnDep,
) -> DocumentDetail:
    """Get a document with its chunks."""
    from opiko.ingest.repositories.pg_chunk import PgChunkRepo
    from opiko.ingest.repositories.pg_document import PgDocumentRepo

    doc_repo = PgDocumentRepo(conn.pg_session_factory)
    chunk_repo = PgChunkRepo(conn.pg_session_factory)

    doc = await doc_repo.get_by_id(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")

    chunks = await chunk_repo.get_by_document(doc_id)
    return DocumentDetail(
        document=DocumentSummary(**doc.model_dump()),
        chunks=[c.model_dump() for c in chunks],
    )
