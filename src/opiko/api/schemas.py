"""API request/response Pydantic models with OpenAPI documentation."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from opiko.ingest.db.pg_models import (
    DocumentStatus,
    EmbeddingStatus,
    EnrichmentStatus,
    ErrorStep,
    FileType,
    JobStatus,
    SourceType,
)

# ---------------------------------------------------------------------------
# Shared
# ---------------------------------------------------------------------------


class ErrorResponse(BaseModel):
    """Standard error response body."""

    detail: str = Field(description="Human-readable error message.")
    error_code: str | None = Field(None, description="Machine-readable error code.")
    request_id: str | None = Field(None, description="Request correlation ID.")


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


class StoreHealthSchema(BaseModel):
    """Health status of a single storage backend."""

    name: str = Field(description="Store identifier.", examples=["postgresql"])
    healthy: bool = Field(description="Whether the store is reachable.")
    latency_ms: float = Field(
        ge=0,
        description="Round-trip check latency in milliseconds.",
    )
    error: str | None = Field(
        None,
        description="Error message if unhealthy.",
    )


class HealthResponse(BaseModel):
    """Aggregated health status across all storage backends."""

    stores: list[StoreHealthSchema] = Field(
        description="Per-store health results.",
    )
    overall_healthy: bool = Field(
        description="True only if every store is healthy.",
    )


# ---------------------------------------------------------------------------
# Ingest — Per-request overrides
# ---------------------------------------------------------------------------


class EmbeddingOverride(BaseModel):
    """Per-request embedding config overrides from Saga."""

    provider: str | None = Field(
        None,
        description="Embedding provider name.",
        examples=["openai", "cohere", "voyage", "ollama", "huggingface"],
    )
    model: str | None = Field(
        None,
        description="Embedding model name.",
        examples=["text-embedding-3-small"],
    )
    dimensions: int | None = Field(
        None,
        description="Embedding dimensions.",
        examples=[1536],
    )
    credential_name: str | None = Field(
        None,
        description="Credential name to use for API key resolution.",
        examples=["default", "prod-key"],
    )


class CleaningOverride(BaseModel):
    """Per-request cleaning config overrides from Saga."""

    strategy: str | None = Field(
        None,
        description="Cleaning strategy.",
        examples=["html_stripper", "whitespace_normalizer", "header_footer_remover"],
    )
    preserve_links: bool | None = Field(
        None,
        description="Keep links in [text](url) format (html_stripper only).",
    )
    preserve_tables: bool | None = Field(
        None,
        description="Keep table content as text (html_stripper only).",
    )
    collapse_newlines: bool | None = Field(
        None,
        description="Collapse 3+ newlines into double newline.",
    )
    trim: bool | None = Field(
        None,
        description="Strip leading/trailing whitespace (whitespace_normalizer only).",
    )
    header_lines: int | None = Field(
        None,
        description="Lines to remove from start (header_footer_remover only).",
        examples=[0, 3],
    )
    footer_lines: int | None = Field(
        None,
        description="Lines to remove from end (header_footer_remover only).",
        examples=[0, 2],
    )


class ChunkingOverride(BaseModel):
    """Per-request chunking config overrides from Saga."""

    strategy: str | None = Field(
        None,
        description="Chunking strategy.",
        examples=[
            "recursive",
            "semantic",
            "fixed",
            "sentence",
            "paragraph",
            "markdown",
        ],
    )
    chunk_size: int | None = Field(
        None,
        description="Maximum chunk size in tokens.",
        examples=[512],
    )
    chunk_overlap: int | None = Field(
        None,
        description="Chunk overlap in tokens.",
        examples=[50],
    )


# ---------------------------------------------------------------------------
# Ingest — Requests
# ---------------------------------------------------------------------------


class IngestRunRequest(BaseModel):
    """Request body for running the ingest pipeline."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "source": "/data/documents",
                    "collection": "legal_docs",
                    "profile": "legal_docs",
                },
                {"source": "https://example.com/paper.pdf"},
            ],
        },
    )

    source: str = Field(
        description="File path or URL to ingest.",
        examples=["/data/documents", "https://example.com/paper.pdf"],
    )
    collection: str = Field(
        "default",
        description="Logical collection to ingest into.",
        examples=["default", "legal_docs"],
    )
    profile: str | None = Field(
        None,
        description="Named source profile for custom chunking/enrichment settings.",
        examples=["legal_docs", "web_content"],
    )
    embedding: EmbeddingOverride | None = Field(
        None,
        description="Per-request embedding config overrides.",
    )
    chunking: ChunkingOverride | None = Field(
        None,
        description="Per-request chunking config overrides.",
    )
    cleaning: CleaningOverride | None = Field(
        None,
        description="Per-request cleaning config overrides.",
    )
    credentials: dict[str, str] | None = Field(
        None,
        description="Per-request credential overrides (e.g. provider API keys).",
    )


class IngestContentRequest(BaseModel):
    """Request body for ingesting inline text content directly."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "content": "The quick brown fox jumps over the lazy dog.",
                    "collection": "notes",
                    "filename": "fox.txt",
                },
            ],
        },
    )

    content: str = Field(
        description="Raw text content to ingest.",
        min_length=1,
    )
    collection: str = Field(
        "default",
        description="Logical collection to ingest into.",
        examples=["default", "notes"],
    )
    metadata: dict[str, Any] | None = Field(
        None,
        description="Arbitrary key-value metadata to attach to the document.",
    )
    filename: str | None = Field(
        None,
        description="Optional filename hint for file extension detection.",
        examples=["notes.md", "report.txt"],
    )
    profile: str | None = Field(
        None,
        description="Named source profile for custom chunking/enrichment settings.",
        examples=["legal_docs", "web_content"],
    )
    embedding: EmbeddingOverride | None = Field(
        None,
        description="Per-request embedding config overrides.",
    )
    chunking: ChunkingOverride | None = Field(
        None,
        description="Per-request chunking config overrides.",
    )
    cleaning: CleaningOverride | None = Field(
        None,
        description="Per-request cleaning config overrides.",
    )
    credentials: dict[str, str] | None = Field(
        None,
        description="Per-request credential overrides (e.g. provider API keys).",
    )


class EnrichRequest(BaseModel):
    """Request body for running enrichment jobs."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"type": "summary", "force": False},
                {"force": True},
            ],
        },
    )

    type: str | None = Field(
        None,
        description=(
            "Enrichment type to run. If omitted, all configured enrichers run. "
            "Values: summary, entities, keywords."
        ),
        examples=["summary", "entities", "keywords"],
    )
    force: bool = Field(
        False,
        description="Re-enrich chunks that were already enriched.",
    )


class ResetRequest(BaseModel):
    """Request body for resetting all stores."""

    confirm: bool = Field(
        description="Must be true to proceed. Safety guard against accidental resets.",
    )


# ---------------------------------------------------------------------------
# Ingest — Responses
# ---------------------------------------------------------------------------


class IngestErrorSchema(BaseModel):
    """An error recorded during an ingest pipeline run."""

    id: uuid.UUID = Field(description="Unique error identifier.")
    job_id: uuid.UUID = Field(description="Parent job identifier.")
    document_id: uuid.UUID | None = Field(
        None,
        description="Document that caused the error, if applicable.",
    )
    error_type: str = Field(
        description="Exception class name.",
        examples=["FileNotFoundError", "ChunkingError"],
    )
    message: str = Field(description="Human-readable error description.")
    traceback: str | None = Field(None, description="Full Python traceback.")
    step: ErrorStep = Field(description="Pipeline step where the error occurred.")
    created_at: datetime = Field(description="When the error was recorded.")


class JobSummary(BaseModel):
    """Compact ingest job representation for list endpoints."""

    id: uuid.UUID = Field(description="Unique job identifier.")
    status: JobStatus = Field(description="Current job status.")
    collection: str | None = Field(None, description="Logical collection, if any.")
    profile: str | None = Field(None, description="Source profile used, if any.")
    total_docs: int = Field(ge=0, description="Total documents processed.")
    succeeded: int = Field(ge=0, description="Documents ingested successfully.")
    failed: int = Field(ge=0, description="Documents that failed.")
    skipped: int = Field(ge=0, description="Documents skipped (already up-to-date).")
    started_at: datetime = Field(description="Job start time.")
    completed_at: datetime | None = Field(None, description="Job completion time.")
    duration_seconds: float | None = Field(
        None,
        description="Total job duration in seconds.",
    )


class JobDetail(BaseModel):
    """Full ingest job with associated errors."""

    job: JobSummary = Field(description="Job summary.")
    errors: list[IngestErrorSchema] = Field(
        description="Errors recorded during this job.",
    )


class IngestReportResponse(BaseModel):
    """Pipeline run result returned from POST /ingest/run."""

    job: JobSummary = Field(description="Job summary.")
    errors: list[IngestErrorSchema] = Field(
        description="Errors encountered during ingestion.",
    )


class RetryResponse(BaseModel):
    """Response from retrying failed documents."""

    message: str = Field(
        description="Summary of the retry operation.",
        examples=["Retried 3 source(s)"],
    )
    reports: list[IngestReportResponse] = Field(
        description="Per-source ingest reports from retried documents.",
    )


class ResetResponse(BaseModel):
    """Response from resetting all stores."""

    message: str = Field(
        description="Confirmation message.",
        examples=["Reset complete"],
    )
    qdrant_collections_deleted: int = Field(
        ge=0,
        description="Number of Qdrant collections deleted.",
    )


class CountResponse(BaseModel):
    """Simple count result from embed/enrich operations."""

    count: int = Field(description="Number of items processed.")


class UploadResponse(BaseModel):
    """Response from a single file upload."""

    report: IngestReportResponse
    original_filename: str = Field(description="Original uploaded filename.")
    file_size_bytes: int = Field(description="Size of the uploaded file in bytes.")


class BatchUploadResponse(BaseModel):
    """Response from batch file upload."""

    total_files: int = Field(description="Total files submitted.")
    succeeded: int = Field(description="Files ingested successfully.")
    failed: int = Field(description="Files that failed to ingest.")
    results: list[UploadResponse] = Field(description="Per-file upload results.")


class DocumentSummary(BaseModel):
    """Compact document representation for list endpoints."""

    id: uuid.UUID = Field(description="Unique document identifier.")
    source: str = Field(
        description="Original file path or URL.",
        examples=["/data/docs/report.pdf"],
    )
    content: str = Field(description="Raw document text content.")
    file_type: FileType = Field(description="Detected file format.")
    content_hash: str = Field(
        min_length=64,
        max_length=64,
        description="SHA-256 hash of the document content.",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Arbitrary key-value metadata.",
    )
    status: DocumentStatus = Field(description="Document lifecycle status.")
    total_chunks: int | None = Field(
        None,
        description="Number of chunks produced.",
    )
    collection: str = Field(
        "default",
        description="Logical collection this document belongs to.",
    )
    profile: str | None = Field(
        None,
        description="Source profile used during ingestion.",
    )
    source_type: SourceType | None = Field(
        None,
        description="How the document was provided (path, upload, url, s3).",
    )
    original_filename: str | None = Field(
        None,
        description="Original filename for uploaded files.",
    )
    file_size_bytes: int | None = Field(
        None,
        description="File size in bytes.",
    )
    s3_key: str | None = Field(
        None,
        description="S3 key of the archived original file.",
    )
    has_archived_file: bool = Field(
        False,
        description="Whether the original file is archived in object storage.",
    )
    created_at: datetime = Field(description="When the document was first ingested.")
    updated_at: datetime = Field(description="When the document was last updated.")


class ChunkSummary(BaseModel):
    """Compact chunk representation."""

    id: uuid.UUID = Field(description="Unique chunk identifier.")
    document_id: uuid.UUID = Field(description="Parent document identifier.")
    content: str = Field(description="Chunk text content.")
    chunk_index: int = Field(ge=0, description="Position within the document.")
    total_chunks: int = Field(ge=0, description="Total chunks in the document.")
    content_hash: str = Field(
        min_length=64,
        max_length=64,
        description="SHA-256 hash of the chunk content.",
    )
    section_title: str | None = Field(
        None,
        description="Detected section heading, if any.",
    )
    page_number: int | None = Field(None, description="Source page number, if known.")
    parent_id: uuid.UUID | None = Field(
        None,
        description="Parent chunk ID for hierarchical chunking.",
    )
    embedding_status: EmbeddingStatus = Field(
        description="Current embedding processing status.",
    )
    enrichment_status: EnrichmentStatus = Field(
        description="Current enrichment processing status.",
    )
    created_at: datetime = Field(description="When the chunk was created.")


class DocumentDetail(BaseModel):
    """Full document with its chunks."""

    document: DocumentSummary = Field(description="Document metadata.")
    chunks: list[ChunkSummary] = Field(
        description="All chunks belonging to this document.",
    )


# ---------------------------------------------------------------------------
# Retrieve — Requests
# ---------------------------------------------------------------------------


class SearchFiltersSchema(BaseModel):
    """Filters to narrow vector search results."""

    source: str | None = Field(
        None,
        description="Filter by document source path prefix.",
        examples=["/data/docs"],
    )
    file_type: str | None = Field(
        None,
        description="Filter by file type.",
        examples=["pdf", "markdown"],
    )
    date_from: datetime | None = Field(
        None,
        description="Include documents created on or after this date.",
    )
    date_to: datetime | None = Field(
        None,
        description="Include documents created on or before this date.",
    )
    custom_tags: list[str] | None = Field(
        None,
        description="Filter by custom metadata tags.",
        examples=[["legal", "contract"]],
    )
    metadata: dict[str, Any] | None = Field(
        None,
        description="Arbitrary key-value metadata filters.",
    )


class SearchRequest(BaseModel):
    """Request body for semantic search."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "query": "What are the key findings?",
                    "top_k": 5,
                    "score_threshold": 0.3,
                },
            ],
        },
    )

    query: str = Field(
        description="Natural language search query.",
        min_length=1,
        max_length=10_000,
        examples=["What are the key findings?"],
    )
    top_k: int | None = Field(
        None,
        ge=1,
        le=100,
        description="Maximum number of results to return.",
    )
    score_threshold: float | None = Field(
        None,
        ge=0.0,
        le=1.0,
        description="Minimum similarity score (0-1) to include a result.",
    )
    collection: str | None = Field(
        None,
        description="Logical collection to search. Omit for all.",
    )
    filters: SearchFiltersSchema | None = Field(
        None,
        description="Optional filters to narrow results.",
    )
    session_id: uuid.UUID | None = Field(
        None,
        description=(
            "Session ID for context-aware search. When provided, "
            "conversation history is used to improve query understanding."
        ),
    )


# ---------------------------------------------------------------------------
# Retrieve — Responses
# ---------------------------------------------------------------------------


class SearchResultItem(BaseModel):
    """A single search result with score, content, and enrichments."""

    chunk_id: uuid.UUID = Field(description="Chunk identifier.")
    document_id: uuid.UUID = Field(description="Parent document identifier.")
    score: float = Field(description="Similarity score (0-1, higher is better).")
    content: str = Field(description="Chunk text content.")
    chunk_index: int = Field(description="Position within the parent document.")
    section_title: str | None = Field(
        None,
        description="Detected section heading.",
    )
    page_number: int | None = Field(None, description="Source page number.")
    source: str = Field(description="Document source path or URL.")
    file_type: str = Field(description="Document file format.")
    summary: str | None = Field(None, description="LLM-generated chunk summary.")
    entities: list[str] | None = Field(
        None,
        description="Extracted named entities.",
    )
    keywords: list[str] | None = Field(None, description="Extracted keywords.")
    parent_content: str | None = Field(None, description="Parent chunk content for expanded context")


class RouteDecisionSchema(BaseModel):
    """Query routing decision metadata."""

    strategy: str = Field(
        description="Chosen search strategy.",
        examples=["vector", "keyword", "hybrid"],
    )
    confidence: float = Field(
        description="Router confidence in the decision (0-1).",
    )
    collection: str | None = Field(
        None,
        description="Collection override from the router, if any.",
    )
    reasoning: str = Field(
        "",
        description="Short explanation of why this strategy was chosen.",
    )


class SearchResultResponse(BaseModel):
    """Full response from a search operation."""

    query_id: uuid.UUID = Field(description="Unique identifier for this search.")
    query_text: str = Field(description="The original query text.")
    original_query: str | None = Field(
        None,
        description=(
            "The user's original query before pre-retrieval transformation. "
            "Only set when pre-retrieval is enabled and the query was rewritten."
        ),
    )
    route_decision: RouteDecisionSchema | None = Field(
        None,
        description=(
            "Query routing decision. Only present when routing is enabled."
        ),
    )
    results: list[SearchResultItem] = Field(description="Ranked search results.")
    total_results: int = Field(description="Number of results returned.")
    latency_ms: float = Field(description="End-to-end search latency in milliseconds.")
    collection: str = Field(description="Collection searched, or 'all'.")
    top_k: int = Field(description="Maximum results requested.")
    score_threshold: float = Field(description="Minimum score threshold applied.")
    session_id: uuid.UUID | None = Field(
        None,
        description="Session ID if this search was part of a session.",
    )
    rewritten_query: str | None = Field(
        None,
        description=(
            "Context-aware rewritten query. Only set when session-based "
            "contextual rewriting was applied."
        ),
    )


class SearchLogSummary(BaseModel):
    """Compact search log entry for list endpoints."""

    query_id: str = Field(description="Unique search identifier.")
    query_text: str = Field(description="The search query text.")
    strategy: str = Field(
        description="Search strategy used.",
        examples=["dense", "hybrid"],
    )
    collection: str = Field(description="Qdrant collection searched.")
    results_count: int = Field(description="Number of results returned.")
    latency_ms: float = Field(description="Search latency in milliseconds.")
    created_at: str | None = Field(None, description="When the search was executed.")


class SearchLogDetail(BaseModel):
    """Full search log entry with chunk IDs and scores."""

    query_id: str = Field(description="Unique search identifier.")
    query_text: str = Field(description="The search query text.")
    strategy: str = Field(description="Search strategy used.")
    collection: str = Field(description="Qdrant collection searched.")
    top_k: int = Field(description="Maximum results requested.")
    score_threshold: float = Field(description="Minimum score threshold applied.")
    results_count: int = Field(description="Number of results returned.")
    result_chunk_ids: list[str] = Field(
        description="Chunk IDs of returned results.",
    )
    result_scores: list[float] = Field(
        description="Similarity scores of returned results.",
    )
    latency_ms: float = Field(description="Search latency in milliseconds.")
    filters_applied: dict[str, Any] | None = Field(
        None,
        description="Filters that were applied to the search.",
    )
    created_at: str | None = Field(None, description="When the search was executed.")


# ---------------------------------------------------------------------------
# Credentials
# ---------------------------------------------------------------------------


class CredentialStoreRequest(BaseModel):
    """Request body to store an encrypted credential."""

    provider: str = Field(
        description="Provider name.",
        examples=["openai", "cohere", "anthropic"],
    )
    name: str = Field(
        description="Credential label.",
        examples=["default", "prod-key"],
    )
    value: str = Field(
        min_length=1,
        description="Raw API key value.",
    )
    base_url: str | None = Field(
        None,
        description="Custom base URL for the provider API. NULL uses provider default.",
        examples=["https://my-proxy.example.com/v1"],
    )


class CredentialMetadata(BaseModel):
    """Credential metadata (no decrypted value)."""

    id: str = Field(description="Unique credential identifier.")
    provider: str = Field(description="Provider name.")
    name: str = Field(description="Credential label.")
    is_active: bool = Field(description="Whether the credential is active.")
    base_url: str | None = Field(
        None, description="Custom base URL, or null for provider default."
    )
    created_at: datetime = Field(description="When the credential was created.")
    last_accessed_at: datetime | None = Field(
        None, description="Last time the credential was decrypted."
    )


class CredentialValidateRequest(BaseModel):
    """Request body to validate a provider credential."""

    provider: str = Field(
        description="Provider to validate.",
        examples=["openai", "cohere", "local", "anthropic"],
    )
    credential_name: str | None = Field(
        None,
        description="DB credential name to look up. Omit to use env var fallback.",
    )


class CredentialValidateResponse(BaseModel):
    """Result of a provider credential validation."""

    success: bool = Field(description="Whether the validation call succeeded.")
    provider: str = Field(description="Provider that was tested.")
    model: str = Field(description="Model used for the test call.")
    latency_ms: float = Field(description="Round-trip latency in milliseconds.")
    error: str | None = Field(None, description="Error message on failure.")


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


class SettingValueInfo(BaseModel):
    """A single setting's resolved value with its source."""

    value: Any = Field(description="Current resolved value (secrets masked).")
    source: str = Field(
        description="Where this value comes from: database, environment, or default.",
        examples=["database", "environment", "default"],
    )


class SettingsResponse(BaseModel):
    """Application settings with secrets masked and source info."""

    settings: dict[str, SettingValueInfo] = Field(
        description="Field name to resolved value with source."
    )


class SettingOverrideInfo(BaseModel):
    """An overridable setting with its resolved value and source."""

    key: str = Field(description="Setting key.")
    value: Any = Field(description="Current resolved value.")
    category: str = Field(
        description="Setting category: safe, careful, or protected.",
        examples=["safe", "careful", "protected"],
    )
    source: str = Field(
        description="Value source: database, environment, or default.",
    )
    updated_at: datetime | None = Field(
        None, description="Last override update time (if from database)."
    )
    updated_by: str | None = Field(None, description="Who last set the override.")


class SettingsOverridesResponse(BaseModel):
    """List of all overridable settings with resolved values."""

    overrides: list[SettingOverrideInfo] = Field(
        description="All overridable settings."
    )


class SettingWriteRequest(BaseModel):
    """Request body for writing a setting override."""

    key: str = Field(description="Setting key to override.")
    value: Any = Field(description="New value for the setting.")
    confirm: bool = Field(
        False,
        description=(
            "Set to true to confirm a protected setting change. "
            "Without confirm, protected writes return a preview."
        ),
    )
    updated_by: str | None = Field(
        None, description="Identifier of the person making the change."
    )
    reason: str | None = Field(
        None, description="Reason for the change (recorded in audit log)."
    )


class SettingImpactAnalysis(BaseModel):
    """Impact analysis for a protected setting change."""

    affected_documents: int = Field(ge=0, description="Number of documents affected.")
    affected_chunks: int = Field(ge=0, description="Number of chunks affected.")
    description: str = Field(description="Human-readable impact description.")
    requires_reprocessing: bool = Field(
        description="Whether existing data needs reprocessing."
    )


class SettingWriteResponse(BaseModel):
    """Result of writing a setting override."""

    key: str = Field(description="Setting key.")
    old_value: Any = Field(description="Previous value.")
    new_value: Any = Field(description="New value.")
    category: str = Field(description="Setting category.")
    warning: str | None = Field(
        None, description="Warning message for careful/protected settings."
    )
    impact: SettingImpactAnalysis | None = Field(
        None, description="Impact analysis (protected settings only)."
    )


class SettingPreviewResponse(BaseModel):
    """Preview of a protected setting change (no write performed)."""

    key: str = Field(description="Setting key.")
    current_value: Any = Field(description="Current resolved value.")
    proposed_value: Any = Field(description="Proposed new value.")
    category: str = Field(description="Setting category.")
    warning: str | None = Field(None, description="Warning message.")
    impact: SettingImpactAnalysis = Field(description="Impact analysis.")


class SettingDeleteResponse(BaseModel):
    """Result of deleting a setting override."""

    key: str = Field(description="Setting key.")
    deleted: bool = Field(description="Whether an override was removed.")
    reverted_to: Any = Field(
        description="Value the setting reverted to (env or default)."
    )


class SettingAuditEntry(BaseModel):
    """A single settings audit log entry."""

    id: str = Field(description="Audit entry ID.")
    key: str = Field(description="Setting key.")
    old_value: Any = Field(description="Previous value.")
    new_value: Any = Field(description="New value.")
    category: str = Field(description="Setting category.")
    changed_by: str | None = Field(None, description="Who made the change.")
    reason: str | None = Field(None, description="Reason for the change.")
    created_at: str | None = Field(None, description="When the change was made.")


class SettingAuditResponse(BaseModel):
    """Paginated audit log response."""

    entries: list[SettingAuditEntry] = Field(description="Audit log entries.")
    total: int = Field(ge=0, description="Total entries matching the query.")


class ProviderStatus(BaseModel):
    """Status of a single provider."""

    provider: str = Field(description="Provider name.")
    type: str = Field(
        description="Provider capability.",
        examples=["embedding", "enrichment", "both"],
    )
    has_env_key: bool = Field(description="Whether an env var API key is set.")
    has_db_credential: bool = Field(
        description="Whether a DB credential exists for this provider."
    )
    configured_as: list[str] = Field(
        description="Config fields where this provider is active.",
        examples=[["embedding_provider"]],
    )


class ProviderStatusResponse(BaseModel):
    """Status of all known providers."""

    providers: list[ProviderStatus] = Field(description="Per-provider status.")


# ---------------------------------------------------------------------------
# Watch
# ---------------------------------------------------------------------------


class WatchRequest(BaseModel):
    """Request body for starting a file system watcher."""

    path: str = Field(description="Directory path to watch.")
    collection: str = Field(
        "default",
        description="Logical collection to ingest changes into.",
    )
    profile: str | None = Field(
        None,
        description="Named source profile for custom chunking/enrichment settings.",
    )
    recursive: bool = Field(
        True,
        description="Whether to watch subdirectories recursively.",
    )


class WatchResponse(BaseModel):
    """Representation of a file system watcher."""

    id: str = Field(description="Unique watcher identifier.")
    path: str = Field(description="Directory path being watched.")
    collection: str = Field(description="Logical collection for ingested changes.")
    status: str = Field(description="Watcher status: running or stopped.")
    created_at: str = Field(
        description="ISO-8601 timestamp when the watcher was created."
    )


# ---------------------------------------------------------------------------
# Collection Settings
# ---------------------------------------------------------------------------


class CollectionSettingWrite(BaseModel):
    """Request body for writing a single collection setting."""

    key: str = Field(description="Setting key to override for this collection.")
    value: Any = Field(description="New value for the setting.")


class CollectionSettingsBatchWrite(BaseModel):
    """Request body for writing multiple collection settings at once."""

    settings: dict[str, Any] = Field(
        description="Map of setting key to value.",
    )


class CollectionSettingsResponse(BaseModel):
    """Collection settings with effective (merged) values."""

    collection: str = Field(description="Collection name.")
    settings: dict[str, Any] = Field(
        description="Collection-level overrides only.",
    )
    effective: dict[str, Any] = Field(
        description=(
            "Effective settings: collection overrides merged on top of global."
        ),
    )


class CollectionSettingWriteResponse(BaseModel):
    """Result of writing a single collection setting."""

    collection: str = Field(description="Collection name.")
    key: str = Field(description="Setting key.")
    value: Any = Field(description="Validated value that was stored.")


class CollectionSettingsBatchWriteResponse(BaseModel):
    """Result of writing multiple collection settings."""

    collection: str = Field(description="Collection name.")
    settings: dict[str, Any] = Field(
        description="Validated settings that were stored.",
    )


class CollectionSettingDeleteResponse(BaseModel):
    """Result of deleting a collection setting."""

    message: str = Field(description="Confirmation message.")
    key: str = Field(description="Setting key that was removed.")


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------


class SessionCreateRequest(BaseModel):
    """Request body to create a conversation session."""

    collection: str | None = Field(
        None, description="Scope the session to a specific collection."
    )
    metadata: dict[str, Any] | None = Field(
        None, description="Arbitrary metadata (e.g., saga workflow_id)."
    )
    ttl_minutes: int | None = Field(
        None,
        ge=1,
        description="Session TTL in minutes. Defaults to global session_ttl_minutes.",
    )


class SessionInfoResponse(BaseModel):
    """Session summary."""

    session_id: uuid.UUID = Field(description="Unique session identifier.")
    status: str = Field(description="Session status: active, closed, or expired.")
    collection: str | None = Field(None, description="Collection scope.")
    turn_count: int = Field(description="Number of search turns recorded.")
    created_at: datetime = Field(description="When the session was created.")
    updated_at: datetime = Field(description="When the session was last updated.")
    expires_at: datetime | None = Field(None, description="When the session expires.")
    metadata: dict[str, Any] = Field(
        default_factory=dict, description="Caller-provided metadata."
    )


class SessionTurnResponse(BaseModel):
    """A single conversation turn."""

    turn_index: int = Field(description="Turn position in the session.")
    query_text: str = Field(description="Original query text.")
    rewritten_query: str | None = Field(
        None, description="Context-aware rewritten query."
    )
    result_summary: str | None = Field(
        None, description="Summary of top search results."
    )
    result_chunk_ids: list[uuid.UUID] | None = Field(
        None, description="Chunk IDs from search results."
    )
    created_at: datetime = Field(description="When this turn was recorded.")


class SessionDetailResponse(SessionInfoResponse):
    """Session with recent conversation turns."""

    turns: list[SessionTurnResponse] = Field(
        default_factory=list, description="Recent conversation turns."
    )
