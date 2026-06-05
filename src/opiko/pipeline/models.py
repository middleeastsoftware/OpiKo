"""Pipeline trace domain models — all frozen Pydantic v2 models.

These models capture a structured, per-stage trace of a single end-to-end
pipeline run (route -> pre_retrieve -> retrieve -> refine) for inspection and
display in the frontend pipeline-trace view.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StageStatus(StrEnum):
    """Outcome of an individual pipeline stage."""

    ok = "ok"
    skipped = "skipped"
    failed = "failed"


class StageTraceBase(BaseModel):
    """Common fields shared by every stage trace."""

    model_config = ConfigDict(frozen=True)

    status: StageStatus
    latency_ms: float
    summary: str
    error: str | None = None


class RouteStage(StageTraceBase):
    """Trace for the query routing/classification stage."""

    stage: Literal["route"] = "route"
    strategy: str | None = None
    confidence: float | None = None
    collection: str | None = None
    reasoning: str | None = None


class PreRetrieveStage(StageTraceBase):
    """Trace for the query transformation/expansion stage."""

    stage: Literal["pre_retrieve"] = "pre_retrieve"
    original_query: str = ""
    transformed_queries: list[str] = Field(default_factory=list)
    technique: str | None = None
    multi_query_count: int = 1
    rrf_used: bool = False


class RetrieveHit(BaseModel):
    """A single vector-search hit captured in the retrieve trace."""

    model_config = ConfigDict(frozen=True)

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    score: float
    preview: str
    source: str
    chunk_index: int


class RetrieveStage(StageTraceBase):
    """Trace for the vector retrieval stage."""

    stage: Literal["retrieve"] = "retrieve"
    top_k: int = 0
    score_threshold: float = 0.0
    filters: dict | None = None
    hits: list[RetrieveHit] = Field(default_factory=list)
    embedding_model: str = ""
    short_circuited: bool = False


class DroppedChunk(BaseModel):
    """A chunk dropped during refine, with the reason it was removed.

    Reason values: dedup | min_length | score | top_n.
    """

    model_config = ConfigDict(frozen=True)

    chunk_id: uuid.UUID
    reason: str


class RankedChunkTrace(BaseModel):
    """A chunk that survived refine, with its scores and final rank."""

    model_config = ConfigDict(frozen=True)

    chunk_id: uuid.UUID
    original_score: float
    rerank_score: float | None = None
    rank: int


class RefineStage(StageTraceBase):
    """Trace for the refine (filter + rerank) stage."""

    stage: Literal["refine"] = "refine"
    steps_applied: list[str] = Field(default_factory=list)
    ranked: list[RankedChunkTrace] = Field(default_factory=list)
    dropped: list[DroppedChunk] = Field(default_factory=list)
    rerank_provider: str | None = None


Stage = RouteStage | PreRetrieveStage | RetrieveStage | RefineStage


class RunStatus(StrEnum):
    """Overall outcome of a pipeline run."""

    running = "running"
    completed = "completed"
    failed = "failed"
    partial = "partial"


class PipelineRunConfig(BaseModel):
    """Per-run configuration for a :class:`PipelineRunner` execution."""

    model_config = ConfigDict(frozen=True)

    collection: str | None = None
    top_k: int = 5
    score_threshold: float = 0.3
    rerank_enabled: bool = True


class PipelineRun(BaseModel):
    """A full end-to-end pipeline run with its ordered stage traces."""

    model_config = ConfigDict(frozen=True)

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    query: str
    collection: str | None = None
    status: RunStatus
    created_at: datetime
    completed_at: datetime | None = None
    total_latency_ms: float
    config: dict = Field(default_factory=dict)
    stages: list[Stage] = Field(default_factory=list)
    search_log_id: uuid.UUID | None = None
    refine_log_id: uuid.UUID | None = None


__all__ = [
    "DroppedChunk",
    "PipelineRun",
    "PipelineRunConfig",
    "PreRetrieveStage",
    "RankedChunkTrace",
    "RefineStage",
    "RetrieveHit",
    "RetrieveStage",
    "RouteStage",
    "RunStatus",
    "Stage",
    "StageStatus",
    "StageTraceBase",
]
