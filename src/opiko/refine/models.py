"""Pydantic v2 domain models for the refine module."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, ConfigDict


class RankedChunk(BaseModel):
    """Output of the refine module — a chunk with final ranking."""

    model_config = ConfigDict(frozen=True)

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    content: str
    original_score: float
    rerank_score: float | None
    rank: int
    chunk_index: int = 0
    source: str
    file_type: str
    section_title: str | None = None
    page_number: int | None = None
    summary: str | None = None
    entities: list[str] | None = None
    keywords: list[str] | None = None
    is_compressed: bool
    compressed_content: str | None = None


class RefineConfig(BaseModel):
    """Runtime config for a refine run."""

    model_config = ConfigDict(frozen=True)

    filter_enabled: bool = True
    dedup_hash: bool = True
    dedup_semantic: bool = True
    dedup_threshold: float = 0.95
    min_chunk_length: int = 20
    rerank_enabled: bool = True
    rerank_provider: str | None = None
    rerank_model: str | None = None
    top_n: int = 3
    rerank_threshold: float | None = None
    compress_enabled: bool = False
    compress_provider: str | None = None
    compress_model: str | None = None


class RefineResult(BaseModel):
    """Complete refine response."""

    model_config = ConfigDict(frozen=True)

    query_text: str
    input_count: int
    output_count: int
    steps_applied: list[str]
    ranked_chunks: list[RankedChunk]
    latency_ms: float


__all__ = ["RankedChunk", "RefineConfig", "RefineResult"]
