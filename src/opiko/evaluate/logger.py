"""Eval logger — non-propagating persistence wrapper."""

from __future__ import annotations

from loguru import logger

from opiko.evaluate.db.pg_models import EvalLogModel
from opiko.evaluate.models import EvalResult
from opiko.evaluate.repository import PgEvalLogRepo


class EvalLogger:
    """Persist evaluation results. Failures never propagate."""

    def __init__(self, repo: PgEvalLogRepo) -> None:
        self._repo = repo

    async def log(self, result: EvalResult, answer: str = "") -> None:
        try:
            model = EvalLogModel(
                id=result.id,
                query_text=result.query_text,
                answer=answer,
                faithfulness=result.faithfulness,
                answer_relevancy=result.answer_relevancy,
                context_precision=result.context_precision,
                context_recall=result.context_recall,
                hallucination=result.hallucination,
                citation_accuracy=result.citation_accuracy,
                overall_score=result.overall_score,
                metrics_detail=[m.model_dump() for m in result.metrics],
                feedback_target=result.feedback_target,
                feedback_reason=result.feedback_reason,
                needs_retry=result.needs_retry,
                judge_model=result.judge_model,
                latency_ms=result.latency_ms,
            )
            await self._repo.create(model)
        except Exception:
            logger.warning(
                "Failed to log evaluation result {id}",
                id=result.id,
            )
