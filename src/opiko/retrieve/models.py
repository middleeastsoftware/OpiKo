"""Pydantic v2 domain models for the retrieve module."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SearchFilters(BaseModel):
    """Filters to narrow vector search results."""

    model_config = ConfigDict(frozen=True)

    source: str | None = None
    file_type: str | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    custom_tags: list[str] | None = None
    metadata: dict[str, Any] | None = None


class SearchQuery(BaseModel):
    """A search query submitted to the retrieve module."""

    model_config = ConfigDict(frozen=True)

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    text: str
    top_k: int | None = None
    score_threshold: float | None = None
    collection: str | None = None
    strategy: str | None = None
    filters: SearchFilters | None = None
    session_id: uuid.UUID | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ScoredChunk(BaseModel):
    """A chunk returned from vector search with its similarity score."""

    model_config = ConfigDict(frozen=True)

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    score: float
    content: str
    chunk_index: int
    section_title: str | None = None
    page_number: int | None = None
    content_hash: str
    source: str
    file_type: str


class EnrichedResult(BaseModel):
    """A search result enriched with metadata from all stores."""

    model_config = ConfigDict(frozen=True)

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    score: float
    content: str
    chunk_index: int
    section_title: str | None = None
    page_number: int | None = None
    source: str
    file_type: str
    content_hash: str
    embedding: list[float] | None = None
    summary: str | None = None
    entities: list[str] | None = None
    keywords: list[str] | None = None
    parent_content: str | None = None


class SearchResponse(BaseModel):
    """Response from a search operation."""

    model_config = ConfigDict(frozen=True)

    query_id: uuid.UUID
    query_text: str
    results: list[EnrichedResult]
    total_results: int
    latency_ms: float
    collection: str
    top_k: int
    score_threshold: float


__all__ = [
    "EnrichedResult",
    "ScoredChunk",
    "SearchFilters",
    "SearchQuery",
    "SearchResponse",
]
