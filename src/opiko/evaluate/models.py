"""Evaluate domain models — all frozen Pydantic v2 models."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _clamp(v: float) -> float:
    return max(0.0, min(1.0, v))


class EvalChunk(BaseModel):
    model_config = ConfigDict(frozen=True)

    chunk_id: uuid.UUID
    content: str
    source: str
    page_number: int | None = None


class EvalCitation(BaseModel):
    model_config = ConfigDict(frozen=True)

    index: int
    chunk_id: uuid.UUID
    source: str
    quote: str


class EvalRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    query_text: str
    answer: str
    context_chunks: list[EvalChunk]
    citations: list[EvalCitation] | None = None
    search_log_id: uuid.UUID | None = None
    refine_log_id: uuid.UUID | None = None
    ground_truth: str | None = None
    metadata: dict[str, Any] | None = None
    query_graph_context: str | None = None
    chunk_graph_contexts: dict[str, str] | None = None


class MetricScore(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    score: float
    reason: str | None = None

    @field_validator("score", mode="before")
    @classmethod
    def clamp_score(cls, v: float) -> float:
        return _clamp(v)


class EvalResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    query_text: str
    faithfulness: float
    answer_relevancy: float
    context_precision: float
    context_recall: float
    hallucination: float
    citation_accuracy: float
    overall_score: float
    metrics: list[MetricScore]
    feedback_target: str | None = None
    feedback_reason: str | None = None
    needs_retry: bool
    judge_model: str
    latency_ms: float
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator(
        "faithfulness",
        "answer_relevancy",
        "context_precision",
        "context_recall",
        "hallucination",
        "citation_accuracy",
        "overall_score",
        mode="before",
    )
    @classmethod
    def clamp_scores(cls, v: float) -> float:
        return _clamp(v)


class BatchEvalRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: list[EvalRequest]


class EvalSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    total: int
    avg_faithfulness: float
    avg_answer_relevancy: float
    avg_context_precision: float
    avg_context_recall: float
    avg_hallucination: float
    avg_citation_accuracy: float
    avg_overall_score: float
    below_threshold_count: int


class BatchEvalResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    results: list[EvalResult]
    summary: EvalSummary
