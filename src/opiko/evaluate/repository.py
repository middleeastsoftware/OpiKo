"""PostgreSQL repository for eval_logs."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from opiko.evaluate.db.pg_models import EvalLogModel
from opiko.evaluate.models import EvalSummary
from opiko.ingest.repositories.pg_base import PgRepoBase


class PgEvalLogRepo(PgRepoBase):
    """CRUD operations for eval_logs table."""

    async def create(
        self,
        log: EvalLogModel,
        *,
        session: AsyncSession | None = None,
    ) -> EvalLogModel:
        async with self._session_scope(session) as s:
            s.add(log)
            await s.flush()
            await s.refresh(log)
            return log

    async def get_by_id(
        self,
        log_id: uuid.UUID,
        *,
        session: AsyncSession | None = None,
    ) -> EvalLogModel | None:
        async with self._session_scope(session) as s:
            return await s.get(EvalLogModel, log_id)

    async def list(
        self,
        limit: int = 20,
        offset: int = 0,
        *,
        session: AsyncSession | None = None,
    ) -> list[EvalLogModel]:
        async with self._session_scope(session) as s:
            stmt = (
                select(EvalLogModel)
                .order_by(EvalLogModel.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            result = await s.scalars(stmt)
            return list(result)

    async def get_summary(
        self,
        days: int = 7,
        *,
        session: AsyncSession | None = None,
    ) -> EvalSummary:
        async with self._session_scope(session) as s:
            cutoff = func.now() - func.make_interval(0, 0, 0, days)
            base = select(EvalLogModel).where(
                EvalLogModel.created_at >= cutoff,
            )
            rows = list(await s.scalars(base))
            if not rows:
                return EvalSummary(
                    total=0,
                    avg_faithfulness=0.0,
                    avg_answer_relevancy=0.0,
                    avg_context_precision=0.0,
                    avg_context_recall=0.0,
                    avg_hallucination=0.0,
                    avg_citation_accuracy=0.0,
                    avg_overall_score=0.0,
                    below_threshold_count=0,
                )
            n = len(rows)
            return EvalSummary(
                total=n,
                avg_faithfulness=sum(r.faithfulness for r in rows) / n,
                avg_answer_relevancy=sum(r.answer_relevancy for r in rows) / n,
                avg_context_precision=sum(r.context_precision for r in rows) / n,
                avg_context_recall=sum(r.context_recall for r in rows) / n,
                avg_hallucination=sum(r.hallucination for r in rows) / n,
                avg_citation_accuracy=sum(r.citation_accuracy for r in rows) / n,
                avg_overall_score=sum(r.overall_score for r in rows) / n,
                below_threshold_count=sum(1 for r in rows if r.needs_retry),
            )

    async def get_feedback_actions(
        self,
        limit: int = 20,
        *,
        session: AsyncSession | None = None,
    ) -> Sequence[EvalLogModel]:
        async with self._session_scope(session) as s:
            stmt = (
                select(EvalLogModel)
                .where(EvalLogModel.feedback_target.is_not(None))
                .order_by(EvalLogModel.created_at.desc())
                .limit(limit)
            )
            result = await s.scalars(stmt)
            return list(result)
