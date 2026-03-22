"""Evaluate API router."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from opiko.api.deps import get_eval_engine
from opiko.evaluate.engine import EvalEngine
from opiko.evaluate.models import (
    BatchEvalRequest,
    BatchEvalResult,
    EvalRequest,
    EvalResult,
    EvalSummary,
)

router = APIRouter()

EngineDep = Annotated[EvalEngine, Depends(get_eval_engine)]


# --- Response schemas for OpenAPI docs ---


class EvalHistoryItem(BaseModel):
    id: uuid.UUID
    query_text: str
    overall_score: float
    feedback_target: str | None
    created_at: datetime


class EvalDetailResponse(BaseModel):
    id: uuid.UUID
    query_text: str
    answer: str
    faithfulness: float
    answer_relevancy: float
    context_precision: float
    context_recall: float
    hallucination: float
    citation_accuracy: float
    overall_score: float
    metrics_detail: list[dict[str, Any]] | None
    feedback_target: str | None
    feedback_reason: str | None
    needs_retry: bool
    judge_model: str
    latency_ms: float | None
    created_at: datetime


class EvalFeedbackItem(BaseModel):
    id: uuid.UUID
    query_text: str
    feedback_target: str | None
    feedback_reason: str | None
    overall_score: float
    created_at: datetime


# --- Endpoints ---


@router.post("/run", response_model=EvalResult)
async def run_evaluation(
    request: EvalRequest,
    engine: EngineDep,
) -> EvalResult:
    """Run a single evaluation."""
    return await engine.evaluate(request)


@router.post("/batch", response_model=BatchEvalResult)
async def run_batch_evaluation(
    request: BatchEvalRequest,
    engine: EngineDep,
) -> BatchEvalResult:
    """Run batch evaluation."""
    return await engine.evaluate_batch(request.items)


@router.get(
    "/history",
    response_model=list[EvalHistoryItem],
)
async def get_history(
    engine: EngineDep,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[EvalHistoryItem]:
    """Get recent evaluation history."""
    repo = engine._logger._repo
    logs = await repo.list(limit=limit, offset=offset)
    return [
        EvalHistoryItem(
            id=log.id,
            query_text=log.query_text,
            overall_score=log.overall_score,
            feedback_target=log.feedback_target,
            created_at=log.created_at,
        )
        for log in logs
    ]


@router.get(
    "/history/{eval_id}",
    response_model=EvalDetailResponse,
)
async def get_eval_detail(
    eval_id: uuid.UUID,
    engine: EngineDep,
) -> EvalDetailResponse:
    """Get single eval log detail."""
    repo = engine._logger._repo
    log = await repo.get_by_id(eval_id)
    if log is None:
        raise HTTPException(
            status_code=404,
            detail="Eval log not found",
        )
    return EvalDetailResponse(
        id=log.id,
        query_text=log.query_text,
        answer=log.answer,
        faithfulness=log.faithfulness,
        answer_relevancy=log.answer_relevancy,
        context_precision=log.context_precision,
        context_recall=log.context_recall,
        hallucination=log.hallucination,
        citation_accuracy=log.citation_accuracy,
        overall_score=log.overall_score,
        metrics_detail=log.metrics_detail,
        feedback_target=log.feedback_target,
        feedback_reason=log.feedback_reason,
        needs_retry=log.needs_retry,
        judge_model=log.judge_model,
        latency_ms=log.latency_ms,
        created_at=log.created_at,
    )


@router.get("/summary", response_model=EvalSummary)
async def get_summary(
    engine: EngineDep,
    days: int = Query(default=7, ge=1, le=365),
) -> EvalSummary:
    """Get aggregate evaluation statistics."""
    repo = engine._logger._repo
    return await repo.get_summary(days=days)


@router.get(
    "/feedback",
    response_model=list[EvalFeedbackItem],
)
async def get_feedback_actions(
    engine: EngineDep,
    limit: int = Query(default=20, ge=1, le=100),
) -> list[EvalFeedbackItem]:
    """Get recent feedback actions."""
    repo = engine._logger._repo
    logs = await repo.get_feedback_actions(limit=limit)
    return [
        EvalFeedbackItem(
            id=log.id,
            query_text=log.query_text,
            feedback_target=log.feedback_target,
            feedback_reason=log.feedback_reason,
            overall_score=log.overall_score,
            created_at=log.created_at,
        )
        for log in logs
    ]
