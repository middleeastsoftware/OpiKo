"""Ingest API endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
)

from opiko.api.deps import (
    ConnDep,
    ResolverDep,
    SettingsDep,
    SettingsResolverDep,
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
    IngestContentRequest,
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
    resolver: ResolverDep,
) -> IngestReportResponse:
    """Run the ingest pipeline on a source."""
    from opiko.shared.profiles import load_profile

    # Apply per-request credential overrides if provided.
    if body.credentials:
        resolver = resolver.with_overrides(body.credentials)

    profile = None
    if body.profile:
        profile = load_profile(body.profile)

    report = await pipeline.run(
        body.source,
        profile,
        collection=body.collection,
        embedding_override=body.embedding.model_dump(exclude_none=True)
        if body.embedding
        else None,
        chunking_override=body.chunking.model_dump(exclude_none=True)
        if body.chunking
        else None,
        cleaning_override=body.cleaning.model_dump(exclude_none=True)
        if body.cleaning
        else None,
    )
    return IngestReportResponse(**report.model_dump())


@router.post(
    "/content",
    response_model=IngestReportResponse,
    summary="Ingest inline text content",
    description=(
        "Accept raw text content directly and ingest it through the pipeline.\n\n"
        "The content is written to a temporary file (extension derived from "
        "`filename` if provided, otherwise `.txt`), processed, and the temp "
        "file is cleaned up automatically."
    ),
    responses={422: {"model": ErrorResponse, "description": "Validation error."}},
)
async def ingest_content(
    req: IngestContentRequest,
    pipeline: PipelineDep,
    resolver: ResolverDep,
) -> IngestReportResponse:
    """Ingest inline text content directly."""
    import os
    import tempfile

    from opiko.shared.profiles import load_profile

    # Apply per-request credential overrides if provided.
    if req.credentials:
        resolver = resolver.with_overrides(req.credentials)

    suffix = ".txt"
    if req.filename:
        _, ext = os.path.splitext(req.filename)
        if ext:
            suffix = ext

    profile = None
    if req.profile:
        profile = load_profile(req.profile)

    with tempfile.NamedTemporaryFile(mode="w", suffix=suffix, delete=False) as f:
        f.write(req.content)
        temp_path = f.name

    try:
        # Use the provided filename as the document source (not the temp path)
        display_source = req.filename or f"content-{req.collection}.txt"
        report = await pipeline.run(
            temp_path,
            profile,
            collection=req.collection,
            original_filename=display_source,
            embedding_override=req.embedding.model_dump(exclude_none=True)
            if req.embedding
            else None,
            chunking_override=req.chunking.model_dump(exclude_none=True)
            if req.chunking
            else None,
            cleaning_override=req.cleaning.model_dump(exclude_none=True)
            if req.cleaning
            else None,
        )
        return IngestReportResponse(**report.model_dump())
    finally:
        os.unlink(temp_path)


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
    settings_resolver: SettingsResolverDep,
    conn: ConnDep,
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

    # Fetch collection-level chunking settings so uploads respect them
    chunking_override = None
    try:
        effective = await settings_resolver.get_effective_for_collection(
            collection, conn.pg_session_factory
        )
        chunking_strategy = effective.get("chunking_strategy")
        chunk_size = effective.get("chunk_size")
        chunk_overlap = effective.get("chunk_overlap")
        if chunking_strategy or chunk_size or chunk_overlap:
            chunking_override = {}
            if chunking_strategy:
                chunking_override["strategy"] = chunking_strategy
            if chunk_size is not None:
                chunking_override["chunk_size"] = int(chunk_size)
            if chunk_overlap is not None:
                chunking_override["chunk_overlap"] = int(chunk_overlap)
    except Exception:
        pass  # Fall back to defaults if settings can't be fetched

    report = await handler.handle_upload(
        filename,
        content,
        collection=collection,
        profile=source_profile,
        chunking_override=chunking_override,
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
    collection: Annotated[
        str | None,
        Query(description="Filter by collection."),
    ] = None,
) -> list[JobSummary]:
    """List ingest jobs with pagination."""
    from opiko.ingest.repositories.pg_job import PgJobRepo

    job_repo = PgJobRepo(conn.pg_session_factory)
    jobs = await job_repo.list(limit=limit, offset=offset, collection=collection)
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
    "/jobs/{job_id}/cancel",
    summary="Cancel an ingest job",
    description=(
        "Cancel a queued or running ingest job.\n\n"
        "Only jobs with status `queued` or `running` can be cancelled. "
        "Returns 404 if the job does not exist or is not in a cancellable state."
    ),
    responses={
        404: {
            "model": ErrorResponse,
            "description": "Job not found or not cancellable.",
        }
    },
)
async def cancel_job(
    job_id: uuid.UUID,
    conn: ConnDep,
) -> dict:
    """Cancel a queued or running ingest job."""
    from opiko.ingest.repositories.pg_job import PgJobRepo

    job_repo = PgJobRepo(conn.pg_session_factory)
    cancelled = await job_repo.cancel_job(job_id)
    if not cancelled:
        raise HTTPException(
            status_code=404,
            detail="Job not found or not cancellable (must be queued or running)",
        )
    return {"message": "Job cancelled", "job_id": str(job_id)}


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

    # Object Store
    if conn.object_store is not None:
        await conn.object_store.delete_prefix("documents/")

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
    return [
        DocumentSummary(**d.model_dump(), has_archived_file=d.s3_key is not None)
        for d in docs
    ]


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
        document=DocumentSummary(
            **doc.model_dump(),
            has_archived_file=doc.s3_key is not None,
        ),
        chunks=[c.model_dump() for c in chunks],
    )


@router.delete(
    "/documents/{doc_id}",
    summary="Delete a document",
    description="Delete a document and all its chunks, embeddings, and enrichments.",
    responses={404: {"model": ErrorResponse, "description": "Document not found."}},
)
async def delete_document_endpoint(
    doc_id: uuid.UUID,
    conn: ConnDep,
    pipeline: PipelineDep,
) -> dict[str, str]:
    """Delete a document and all related data."""
    from opiko.ingest.repositories.pg_document import PgDocumentRepo

    doc_repo = PgDocumentRepo(conn.pg_session_factory)
    doc = await doc_repo.get_by_id(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")

    await pipeline._coordinator.delete_document(doc_id)
    return {"status": "deleted", "document_id": str(doc_id)}


_MIME_MAP: dict[str, str] = {
    "pdf": "application/pdf",
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "markdown": "text/markdown",
    "txt": "text/plain",
    "html": "text/html",
    "url": "text/html",
}


@router.get(
    "/documents/{doc_id}/file",
    summary="Download original document file",
    description=(
        "Download the original archived file for a document.\n\n"
        "Requires object storage to be enabled and the file to have been "
        "archived during ingestion."
    ),
    responses={
        404: {"model": ErrorResponse, "description": "Document or file not found."},
    },
)
async def download_document_file(
    doc_id: uuid.UUID,
    conn: ConnDep,
) -> Response:
    """Download the archived original file for a document."""
    from pathlib import PurePosixPath

    from opiko.ingest.repositories.pg_document import PgDocumentRepo

    if conn.object_store is None:
        raise HTTPException(
            status_code=404,
            detail="Object storage not configured",
        )

    doc_repo = PgDocumentRepo(conn.pg_session_factory)
    doc = await doc_repo.get_by_id(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")

    if doc.s3_key is None:
        raise HTTPException(
            status_code=404,
            detail="No archived file available",
        )

    data = await conn.object_store.get(doc.s3_key)
    filename = doc.original_filename or PurePosixPath(doc.s3_key).name
    media_type = _MIME_MAP.get(doc.file_type.value, "application/octet-stream")

    return Response(
        content=data,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )
