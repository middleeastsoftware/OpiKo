"""FastAPI application factory with lifespan management."""

from __future__ import annotations

import uuid as _uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware

from opiko.ingest.db.connections import ConnectionManager
from opiko.shared.config import get_settings
from opiko.shared.exceptions import (
    EvaluateError,
    RetrieveError,
    SettingsError,
    StoreError,
    UploadError,
)

DESCRIPTION_MD = """\
**OpiKo** is a modular RAG (Retrieval-Augmented Generation) system for document
ingestion, enrichment, and semantic search.

## Architecture

OpiKo uses a **tri-store architecture**:

| Store | Role |
|-------|------|
| **PostgreSQL** | Source of truth — documents, chunks, jobs, transactional data |
| **MongoDB** | Flexible metadata and enrichment data (summaries, entities, keywords) |
| **Qdrant** | Vector embeddings for semantic similarity search |

## Collections

Documents are organized into **logical collections** (default: `"default"`).
Collections scope ingestion, deduplication, and search:

* Ingest with `collection` to group documents
* Search with `collection` to scope results; omit for cross-collection search
* Qdrant isolation is via payload filtering — one physical collection
  per embedding model

## API Sections

* **Health** — connectivity checks for all storage backends
* **Ingest** — document ingestion pipeline: discover, load, chunk, embed, enrich
* **Retrieve** — semantic search with collection-scoped filtering,
  result hydration, and search history
* **Evaluate** — RAG response quality assessment via RAGAS metrics,
  citation accuracy, and intelligent feedback routing
* **Credentials** — encrypted API key management for embedding and enrichment providers
* **Settings** — read-only application configuration and provider status overview
"""

TAG_METADATA = [
    {
        "name": "health",
        "description": "Storage backend connectivity and readiness checks.",
    },
    {
        "name": "ingest",
        "description": (
            "Document ingestion pipeline — load, chunk, store, embed, "
            "and enrich documents from local files or URLs."
        ),
    },
    {
        "name": "retrieve",
        "description": (
            "Semantic search — query vector embeddings, filter results, "
            "hydrate with metadata and enrichments, and browse search history."
        ),
    },
    {
        "name": "evaluate",
        "description": (
            "RAG response quality evaluation — RAGAS metrics, "
            "citation accuracy, feedback routing, and evaluation history."
        ),
    },
    {
        "name": "pipeline",
        "description": (
            "Run the retrieval pipeline end-to-end and inspect per-stage traces."
        ),
    },
    {
        "name": "credentials",
        "description": "Manage encrypted API credentials for providers.",
    },
    {
        "name": "settings",
        "description": "View application configuration and provider status.",
    },
    {
        "name": "watch",
        "description": "Manage file system watchers for continuous ingestion.",
    },
    {
        "name": "collection-settings",
        "description": (
            "Per-collection settings — override global settings at the "
            "collection level for embedding, chunking, retrieval, etc."
        ),
    },
]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    from loguru import logger

    from opiko.shared.repositories.pg_settings import PgSettingsOverrideRepo
    from opiko.shared.settings_resolver import SettingsResolver

    settings = get_settings()
    conn = ConnectionManager(settings)
    await conn.initialize()

    app.state.connections = conn
    app.state.settings = settings
    app.state.store_status = conn.store_status

    # Settings resolver needs PG — skip if PG is down
    if conn.store_status.get("postgresql"):
        try:
            override_repo = PgSettingsOverrideRepo(conn.pg_session_factory)
            settings_resolver = SettingsResolver(settings, override_repo)
            await settings_resolver.load_overrides()
            app.state.settings_resolver = settings_resolver
        except Exception:
            logger.exception("Failed to load settings overrides — using defaults")
            app.state.settings_resolver = SettingsResolver(settings, None)
    else:
        logger.warning("PostgreSQL unavailable — settings overrides disabled")
        app.state.settings_resolver = SettingsResolver(settings, None)

    # Startup status log
    status = conn.store_status
    ready = [k for k, v in status.items() if v]
    down = [k for k, v in status.items() if not v]
    if down:
        logger.warning(
            f"OpiKo started in DEGRADED mode — ready: {ready}, unavailable: {down}"
        )
    else:
        logger.info(f"OpiKo started — all stores ready: {ready}")

    yield
    await conn.close()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="OpiKo API",
        version="0.1.0",
        summary=(
            "Modular RAG system for document ingestion, "
            "enrichment, and semantic search."
        ),
        description=DESCRIPTION_MD,
        contact={"name": "OpiKo", "email": "berk.kirik@outlook.com"},
        license_info={"name": "MIT"},
        openapi_tags=TAG_METADATA,
        lifespan=lifespan,
    )

    # -- Middleware --

    @app.middleware("http")
    async def add_request_id(request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("X-Request-ID") or str(_uuid.uuid4())
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        # Wildcard origins + credentials is rejected by browsers (CORS spec).
        # OpiKo uses no cookie auth and the SPA calls via a same-origin proxy,
        # so credentials aren't needed; keeping this False makes "*" valid.
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # -- Global exception handlers --

    @app.exception_handler(RetrieveError)
    async def retrieve_error_handler(request, exc):  # type: ignore[no-untyped-def]
        return JSONResponse(
            status_code=503,
            content={
                "detail": str(exc),
                "error_code": "RETRIEVE_ERROR",
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    @app.exception_handler(StoreError)
    async def store_error_handler(request, exc):  # type: ignore[no-untyped-def]
        return JSONResponse(
            status_code=503,
            content={
                "detail": str(exc),
                "error_code": "STORE_ERROR",
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    @app.exception_handler(EvaluateError)
    async def evaluate_error_handler(request, exc):  # type: ignore[no-untyped-def]
        return JSONResponse(
            status_code=503,
            content={
                "detail": str(exc),
                "error_code": "EVALUATE_ERROR",
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    @app.exception_handler(UploadError)
    async def upload_error_handler(request, exc):  # type: ignore[no-untyped-def]
        return JSONResponse(
            status_code=400,
            content={
                "detail": str(exc),
                "error_code": "UPLOAD_ERROR",
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    @app.exception_handler(SettingsError)
    async def settings_error_handler(request, exc):  # type: ignore[no-untyped-def]
        return JSONResponse(
            status_code=400,
            content={
                "detail": str(exc),
                "error_code": "SETTINGS_ERROR",
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    # -- Root & meta routes --

    @app.get("/", include_in_schema=False)
    async def root() -> dict[str, str | None]:
        """Service descriptor with discovery links — avoids a bare 404 at /."""
        return {
            "name": app.title,
            "version": app.version,
            "status": "ok",
            "docs": app.docs_url,
            "redoc": app.redoc_url,
            "openapi": app.openapi_url,
            "health": "/health",
        }

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon() -> Response:
        """Silence the browser's automatic favicon request (no asset bundled)."""
        return Response(status_code=204)

    # -- Routers --

    from opiko.api.routers import (
        chat,
        collection_settings,
        credentials,
        evaluate,
        health,
        ingest,
        pipeline,
        retrieve,
        settings,
        settings_overrides,
        watch,
    )

    app.include_router(health.router, tags=["health"])
    app.include_router(ingest.router, prefix="/ingest", tags=["ingest"])
    app.include_router(retrieve.router, prefix="/retrieve", tags=["retrieve"])
    app.include_router(chat.router, prefix="/retrieve", tags=["retrieve"])
    app.include_router(evaluate.router, prefix="/evaluate", tags=["evaluate"])
    app.include_router(pipeline.router, prefix="/pipeline", tags=["pipeline"])
    app.include_router(credentials.router, prefix="/credentials", tags=["credentials"])
    app.include_router(settings.router, prefix="/settings", tags=["settings"])
    app.include_router(
        settings_overrides.router,
        prefix="/settings/overrides",
        tags=["settings-overrides"],
    )
    app.include_router(watch.router, prefix="/ingest", tags=["watch"])
    app.include_router(
        collection_settings.router,
        prefix="/collections",
        tags=["collection-settings"],
    )

    return app
